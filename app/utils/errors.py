from __future__ import annotations


class ProcessingError(Exception):
    def __init__(self, title: str, message: str, log_path=None):
        super().__init__(f"{title}: {message}")
        self.title = title
        self.message = message
        self.log_path = log_path


class Cancelled(Exception):
    pass
