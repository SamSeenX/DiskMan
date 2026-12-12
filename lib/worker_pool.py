"""Small daemon-thread worker pool used by the scan engine."""
import queue
import threading


class WorkerPool:
    """Runs submitted callables on daemon threads; failures are swallowed."""

    def __init__(self, size):
        self.queue = queue.Queue()
        self.workers = []
        for _ in range(size):
            t = threading.Thread(target=self._worker, daemon=True)
            t.start()
            self.workers.append(t)

    def _worker(self):
        while True:
            try:
                task = self.queue.get()
                if task is None:
                    break
                task()
            except Exception:
                pass
            finally:
                self.queue.task_done()

    def submit(self, fn):
        self.queue.put(fn)

    def shutdown(self):
        # Drop queued work, then send one sentinel per worker.
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
                self.queue.task_done()
            except queue.Empty:
                break
        for _ in self.workers:
            self.queue.put(None)
