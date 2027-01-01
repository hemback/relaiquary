# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import time

import numpy as np
from PySide6.QtCore import QMutex, QThread, QWaitCondition, Signal

import config
import db
from backends import EmbeddingModel, LocalChatBackend, RemoteServerBackend
from prompts import build_chat_prompt, build_insight_prompt


class AIEngine(QThread):
    """
    Background worker thread managing the task queue for vector embeddings,
    multi-scope psychological insights, and RAG chat responses.
    """
    vector_ready = Signal(str)
    embeddings_drained = Signal()
    # Emits (scope, chunk, generation_id)
    insight_chunk_ready = Signal(str, str, int)
    # Emits (scope, generation_id) when finished
    insight_ready = Signal(str, int)
    chat_chunk_ready = Signal(str)
    chat_response = Signal(str)
    status_changed = Signal(str)
    error_signal = Signal(str)

    def __init__(self):
        super().__init__()
        self.embed_backend = None
        self.chat_backend = None

        self.queue = []
        self.mutex = QMutex()
        self.cond = QWaitCondition()
        self.is_running = True

        self.current_scope = None
        self._embedding_in_progress = False
        self.interrupt_flag = False
        self.wipe_flag = False

        # Generation counters prevent stale queued signals from aborted tasks from polluting UI
        self.scope_generations = {
            "entry": 0,
            "weekly": 0,
            "monthly": 0,
        }

    def get_scope_generation(self, scope: str) -> int:
        """Returns the active generation ID for a given insight scope."""
        self.mutex.lock()
        try:
            return self.scope_generations.get(scope, 0)
        finally:
            self.mutex.unlock()

    def has_pending_embeddings(self) -> bool:
        """Returns True if an embedding task is currently running or queued."""
        self.mutex.lock()
        try:
            return self._embedding_in_progress or any(
                t["type"] == "embed" for t in self.queue
            )
        finally:
            self.mutex.unlock()

    def _is_stopped(self) -> bool:
        self.mutex.lock()
        try:
            return not self.is_running
        finally:
            self.mutex.unlock()

    def _get_interrupt_state(self) -> tuple[bool, bool, bool]:
        """Returns (is_running, interrupt_flag, wipe_flag) atomically."""
        self.mutex.lock()
        try:
            return self.is_running, self.interrupt_flag, self.wipe_flag
        finally:
            self.mutex.unlock()

    def _release_backends(self):
        """Releases local model VRAM cleanly on the worker thread."""
        if self.chat_backend is not None:
            try:
                self.chat_backend.close()
            finally:
                self.chat_backend = None
        if self.embed_backend is not None:
            try:
                self.embed_backend.close()
            finally:
                self.embed_backend = None

    def run(self):
        try:
            try:
                # 1. Always load the local embedding model
                self.embed_backend = EmbeddingModel(
                    model_path=config.get_embed_model_path(),
                    model_name=config.settings["EMBED_MODEL_NAME"],
                    status_callback=self.status_changed.emit,
                )

                if self._is_stopped():
                    return

                # 2. Initialize either the Local Chat Model or Remote Server Backend
                if config.settings.get("CHAT_BACKEND") == "local":
                    self.chat_backend = LocalChatBackend(
                        model_path=config.get_chat_model_path(),
                        model_name=config.settings["CHAT_MODEL_NAME"],
                        n_ctx=config.get_max_context_length(),
                        status_callback=self.status_changed.emit,
                    )
                else:
                    self.chat_backend = RemoteServerBackend(
                        server_url=config.settings.get("SERVER_URL", ""),
                        launch_cmd=config.settings.get("SERVER_LAUNCH_CMD", ""),
                        status_callback=self.status_changed.emit,
                        stop_check=self._is_stopped,
                    )

                if self._is_stopped():
                    return

                self.status_changed.emit("Sanctum Ready")

            except Exception as e:
                print(f"AI Engine Error: Failed to initialize models: {e}")
                self.status_changed.emit("Engine Offline")
                self.error_signal.emit(f"Initialization Error: {e}")
                return

            # Main Task Loop
            while True:
                self.mutex.lock()
                try:
                    if not self.queue and self.is_running:
                        self.cond.wait(self.mutex)

                    if not self.is_running:
                        break

                    if not self.queue:
                        continue

                    task = self.queue.pop(0)
                    self.interrupt_flag = False
                    self.wipe_flag = False
                    self.current_scope = (
                        task.get("scope", "entry") if task["type"] == "insight" else None
                    )
                    self._embedding_in_progress = (task["type"] == "embed")
                finally:
                    self.mutex.unlock()

                # Route task by type
                if task["type"] == "embed":
                    self.process_embedding(task)
                elif task["type"] == "insight":
                    self.generate_insight(task)
                elif task["type"] == "chat":
                    self.process_chat(task)

                self.mutex.lock()
                try:
                    self.current_scope = None
                    was_embed = self._embedding_in_progress
                    self._embedding_in_progress = False
                    has_more_embeds = any(t["type"] == "embed" for t in self.queue)
                    emit_drained = was_embed and not has_more_embeds and self.is_running
                    idle = (len(self.queue) == 0 and self.is_running)
                finally:
                    self.mutex.unlock()

                if emit_drained:
                    self.embeddings_drained.emit()
                if idle:
                    self.status_changed.emit("Sanctum Ready")
        finally:
            self._release_backends()

    # --- QUEUEING METHODS ---
    def queue_embedding_and_insight(self, entry_id: int, text: str):
        """Chains embedding and single-entry insight generation together for saved entries."""
        self.mutex.lock()
        try:
            self.scope_generations["entry"] = self.scope_generations.get("entry", 0) + 1
            gen_id = self.scope_generations["entry"]
            self.queue.append({"type": "embed", "entry_id": entry_id, "text": text})
            self.queue.append(
                {
                    "type": "insight",
                    "scope": "entry",
                    "text": text,
                    "gen_id": gen_id,
                }
            )
            self.cond.wakeAll()
        finally:
            self.mutex.unlock()

    def queue_embedding(self, entry_id: int, text: str):
        """Queues ONLY the embedding task (ideal for full database rebuilds)."""
        self.mutex.lock()
        try:
            self.queue.append({"type": "embed", "entry_id": entry_id, "text": text})
            self.cond.wakeAll()
        finally:
            self.mutex.unlock()

    def remove_pending_embedding(self, entry_id: int):
        """Removes any queued embedding tasks for a deleted entry."""
        self.mutex.lock()
        try:
            self.queue = [
                t
                for t in self.queue
                if not (t["type"] == "embed" and t.get("entry_id") == entry_id)
            ]
        finally:
            self.mutex.unlock()

    def queue_periodic_insight(self, scope: str, entries_text: str):
        """Queues an insight synthesis ('entry', 'weekly', or 'monthly')."""
        self.mutex.lock()
        try:
            self.scope_generations[scope] = self.scope_generations.get(scope, 0) + 1
            gen_id = self.scope_generations[scope]
            self.queue.append(
                {
                    "type": "insight",
                    "scope": scope,
                    "text": entries_text,
                    "gen_id": gen_id,
                }
            )
            self.cond.wakeAll()
        finally:
            self.mutex.unlock()

    def queue_chat(self, user_query: str):
        """Queues a chat query at the absolute front of the line so it executes next."""
        self.mutex.lock()
        try:
            self.queue.insert(0, {"type": "chat", "query": user_query})
            self.cond.wakeAll()
        finally:
            self.mutex.unlock()

    def interrupt(self, wipe: bool = False, wipe_embeds: bool = False):
        """Signals the current task to halt. Optionally scrubs queued insight and/or embed tasks."""
        self.mutex.lock()
        try:
            self.interrupt_flag = True
            self.wipe_flag = wipe

            if wipe:
                for scope in self.scope_generations:
                    self.scope_generations[scope] += 1
                self.queue = [t for t in self.queue if t["type"] != "insight"]

            if wipe_embeds:
                self.queue = [t for t in self.queue if t["type"] != "embed"]
        finally:
            self.mutex.unlock()

    def interrupt_scope(self, target_scope: str):
        """
        Scrubs a specific insight scope ('entry', 'weekly', or 'monthly') from the queue,
        and aborts the active generation only if it matches target_scope.
        """
        self.mutex.lock()
        try:
            self.scope_generations[target_scope] = (
                self.scope_generations.get(target_scope, 0) + 1
            )
            self.queue = [
                t
                for t in self.queue
                if not (t["type"] == "insight" and t.get("scope", "entry") == target_scope)
            ]
            if self.current_scope == target_scope:
                self.interrupt_flag = True
                self.wipe_flag = True
        finally:
            self.mutex.unlock()

    def stop(self):
        """Safely signals the worker loop to exit and waits for thread termination."""
        self.mutex.lock()
        try:
            self.is_running = False
            self.interrupt_flag = True
            self.wipe_flag = True
            for scope in self.scope_generations:
                self.scope_generations[scope] += 1
            self.queue.clear()
            self.cond.wakeAll()
        finally:
            self.mutex.unlock()
        self.wait()

    # --- PROCESSING METHODS (Run in Background Thread) ---
    def process_embedding(self, task: dict):
        try:
            entry_id = task["entry_id"]
            self.status_changed.emit("Indexing relic vectors...")
            print(f"AI Engine: Slicing and vectorizing database ID #{entry_id}...")

            # Split the journal entry by double newlines (paragraphs) and remove empty ones
            raw_chunks = [
                chunk.strip() for chunk in task["text"].split("\n\n") if chunk.strip()
            ]

            processed_chunks = []
            for chunk_text in raw_chunks:
                if self._is_stopped():
                    return
                vector = self.embed_backend.embed_document(chunk_text)
                processed_chunks.append((chunk_text, vector))

            db.save_chunks(entry_id, processed_chunks)

            success_msg = (
                f"Saved {len(processed_chunks)} vector chunks for database ID #{entry_id}."
            )
            print(f"AI Engine: {success_msg}")
            self.vector_ready.emit(success_msg)

        except Exception as e:
            print(f"AI Engine Error: {e}")
            self.error_signal.emit(f"Embedding Error: {e}")

    def generate_insight(self, task: dict):
        scope = task.get("scope", "entry")
        gen_id = task.get("gen_id", 0)
        partial = task.get("partial_text", "")
        prompt = build_insight_prompt(scope, task["text"], partial)

        if partial:
            print(f"AI Engine: Resuming {scope.capitalize()} Insight...")
        else:
            print(f"AI Engine: Generating {scope.capitalize()} Insight...")

        self.status_changed.emit(f"Distilling {scope.capitalize()}...")

        scope_context_map = {
            "entry": config.settings.get("ENTRY_MAX_CONTEXT", 8192),
            "weekly": config.settings.get("WEEKLY_MAX_CONTEXT", 16384),
            "monthly": config.settings.get("MONTHLY_MAX_CONTEXT", 32768),
        }
        max_ctx = scope_context_map.get(scope, 8192)
        temp = config.settings.get("INSIGHT_TEMPERATURE", 0.7)
        generated_text = partial

        try:
            for text_piece in self.chat_backend.stream(prompt, max_ctx, temp):
                running, interrupted, wiped = self._get_interrupt_state()
                if not running or interrupted:
                    if running and not wiped:
                        # Save progress and re-queue right behind any pending chat tasks
                        resume_task = task.copy()
                        resume_task["partial_text"] = generated_text

                        self.mutex.lock()
                        try:
                            insert_pos = 0
                            while (
                                insert_pos < len(self.queue)
                                and self.queue[insert_pos]["type"] == "chat"
                            ):
                                insert_pos += 1
                            self.queue.insert(insert_pos, resume_task)
                        finally:
                            self.mutex.unlock()
                        print(f"AI Engine: Paused {scope.capitalize()} Insight.")
                    else:
                        print(f"AI Engine: Wiped {scope.capitalize()} Insight.")
                    return

                generated_text += text_piece
                self.insight_chunk_ready.emit(scope, text_piece, gen_id)

            running, _interrupted, wiped = self._get_interrupt_state()
            if running and not wiped:
                self.insight_ready.emit(scope, gen_id)
                print(f"AI Engine: {scope.capitalize()} insight complete.")

        except Exception as e:
            self.error_signal.emit(f"{scope.capitalize()} Insight Error: {e}")

    def process_chat(self, task: dict):
        try:
            user_query = task["query"]
            self.status_changed.emit("Consulting the Relics...")
            print(f"AI Engine: Searching memory for: '{user_query}'")

            query_vector = self.embed_backend.embed_query(user_query)
            results = db.search_similar_chunks(
                query_vector, limit=config.settings["DB_QUERY_LIMIT"]
            )

            context_block = ""
            for result in results:
                date_str = result.get("entry_date") or "Unknown Date"
                title_str = result.get("title") or "Untitled"
                context_block += (
                    f"--- Date: {date_str} | Title: {title_str} ---\n"
                    f"{result['chunk_text']}\n\n"
                )

            prompt = build_chat_prompt(context_block, user_query)
            print("AI Engine: Streaming insightful chat response...")

            max_ctx = config.settings.get("CHAT_MAX_CONTEXT", 8192)
            temp = config.settings["CHAT_TEMPERATURE"]

            for text_piece in self.chat_backend.stream(prompt, max_ctx, temp):
                running, interrupted, wiped = self._get_interrupt_state()
                if not running or (interrupted and wiped):
                    print("AI Engine: Chat stream interrupted.")
                    break
                self.chat_chunk_ready.emit(text_piece)

            if not self._is_stopped():
                self.chat_response.emit("")
                print("AI Engine: Chat stream complete.")

        except Exception as e:
            self.error_signal.emit(f"Chat Error: {e}")


class MapEngine(QThread):
    """Background worker thread that calculates the 2D UMAP projection for the Psychic Map."""
    umap_ready = Signal(list)
    error_signal = Signal(str)

    def run(self):
        try:
            import umap

            t0 = time.perf_counter()
            print("Map Engine: Calculating 2D UMAP projection...")
            data = db.get_all_vectors_and_metadata()

            # UMAP requires n_neighbors >= 2 (at least 3 data points)
            if len(data) < 3:
                print(
                    f"Map Engine: Skipped projection ({len(data)} fragments indexed; at least 3 required)."
                )
                self.umap_ready.emit([])
                return

            X = np.array([item["vector"] for item in data])
            n_neighbors = min(15, len(X) - 1)
            # Spectral initialization can fail on very small datasets (3-4 points)
            init_mode = "random" if len(X) < 5 else "spectral"

            reducer = umap.UMAP(
                n_neighbors=n_neighbors,
                n_components=2,
                metric="cosine",
                min_dist=0.25,
                init=init_mode,
                random_state=42,
                n_jobs=1,
            )
            projection = reducer.fit_transform(X)

            mapped_data = []
            for i, item in enumerate(data):
                mapped_data.append(
                    {
                        "x": float(projection[i, 0]),
                        "y": float(projection[i, 1]),
                        "title": item["title"],
                        "entry_date": item.get("entry_date", ""),
                        "filename": item["filename"],
                        "chunk_text": item["chunk_text"],
                    }
                )

            elapsed = time.perf_counter() - t0
            print(
                f"Map Engine: 2D UMAP projection complete "
                f"({len(mapped_data)} fragments mapped in {elapsed:.2f}s)."
            )
            self.umap_ready.emit(mapped_data)
        except Exception as e:
            self.error_signal.emit(f"Map Generation Error: {e}")