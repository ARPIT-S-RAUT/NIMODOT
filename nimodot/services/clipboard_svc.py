"""Lightweight Clipboard History service with pinning for the notch Clipboard tab."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication


@dataclass
class ClipItem:
    text: str
    pinned: bool = False


class ClipboardHistoryService(QObject):
    changed = Signal()

    def __init__(self, max_items: int = 18) -> None:
        super().__init__()
        self._max_items = max_items
        self._items: list[ClipItem] = []
        self._ignore_next = False
        cb = QApplication.clipboard()
        if cb is not None:
            cb.dataChanged.connect(self._on_data_changed)
            seed = (cb.text() or "").strip()
            if seed:
                self._items.append(ClipItem(text=seed[:280]))

    def items(self) -> list[ClipItem]:
        # Pinned items stay on top
        pinned = [i for i in self._items if i.pinned]
        rest = [i for i in self._items if not i.pinned]
        return pinned + rest

    def _on_data_changed(self) -> None:
        if self._ignore_next:
            self._ignore_next = False
            return
        cb = QApplication.clipboard()
        if cb is None:
            return
        txt = (cb.text() or "").strip()
        if not txt:
            return
        txt = txt[:280]
        existing = next((i for i in self._items if i.text == txt), None)
        if existing:
            was_pinned = existing.pinned
            self._items.remove(existing)
            self._items.insert(0, ClipItem(text=txt, pinned=was_pinned))
        else:
            self._items.insert(0, ClipItem(text=txt))
        if len(self._items) > self._max_items:
            # Drop oldest unpinned item
            for idx in range(len(self._items) - 1, -1, -1):
                if not self._items[idx].pinned:
                    self._items.pop(idx)
                    break
        self.changed.emit()

    def copy_text(self, text: str) -> None:
        cb = QApplication.clipboard()
        if cb is None:
            return
        self._ignore_next = True
        cb.setText(text)

    def toggle_pin(self, text: str) -> None:
        for i in self._items:
            if i.text == text:
                i.pinned = not i.pinned
                break
        self.changed.emit()

    def remove(self, text: str) -> None:
        self._items = [i for i in self._items if i.text != text]
        self.changed.emit()

    def clear_unpinned(self) -> None:
        self._items = [i for i in self._items if i.pinned]
        self.changed.emit()
