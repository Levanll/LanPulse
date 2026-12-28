"""A local diagnostic index dialog. Selection navigates; it never runs a read."""
from __future__ import annotations

from math import ceil

from PySide6.QtCore import QEvent, QItemSelectionModel, QPointF, QSize, Qt
from PySide6.QtGui import QPalette, QTextLayout, QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget,
    QListWidgetItem, QPushButton, QScrollArea, QStyle, QStyledItemDelegate,
    QStyleOptionViewItem, QVBoxLayout,
)

from app.ui.diagnostic_index_model import INDEX_IDS, QUERY_LIMIT, IndexEntry, filter_entries
from app.ui.pages.dns_registration_config import _GuideText
from core.i18n import t


class _SearchInput(QLineEdit):
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # Native minimum width uses the largest glyph in the whole font.
        # A one-line search can scroll text; reserve normal input space plus
        # padding/clear affordance while keeping the native font-safe height.
        native = super().minimumSizeHint()
        width = max(140, self.fontMetrics().horizontalAdvance("xxxxxx") + 40)
        return QSize(width, native.height())

    def sizeHint(self) -> QSize:  # noqa: N802
        native = super().sizeHint()
        minimum = self.minimumSizeHint()
        return QSize(max(240, minimum.width()), max(native.height(), minimum.height()))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()  # Searching never accepts the dialog.
            return
        super().keyPressEvent(event)


_TITLE_X_PAD = 6
_TITLE_Y_PAD = 4


def _title_layout(text, font, width, direction):
    """Lay out the exact title, including words too wide for one line."""
    layout = QTextLayout(text, font)
    text_option = QTextOption()
    text_option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    text_option.setTextDirection(direction)
    layout.setTextOption(text_option)
    height = 0.0
    layout.beginLayout()
    try:
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(max(1, width))
            line.setPosition(QPointF(0, height))
            height += line.height()
    finally:
        layout.endLayout()
    return layout, ceil(height)


class _TitleDelegate(QStyledItemDelegate):
    """One full-width native row, with matching measured and painted wrapping."""

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        width = max(1, self.parent().viewport().width() - 2)
        _, height = _title_layout(opt.text, opt.font, width - 2 * _TITLE_X_PAD, opt.direction)
        return QSize(width, height + 2 * _TITLE_Y_PAD)

    def paint(self, painter, option, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        # Keep native selected/focused/disabled background and focus frame.
        background = QStyleOptionViewItem(opt)
        background.text = ""
        background.showDecorationSelected = True
        style = self.parent().style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, background, painter, opt.widget)
        layout, _ = _title_layout(opt.text, opt.font, opt.rect.width() - 2 * _TITLE_X_PAD, opt.direction)
        role = (QPalette.ColorRole.HighlightedText
                if opt.state & QStyle.StateFlag.State_Selected else QPalette.ColorRole.Text)
        group = (QPalette.ColorGroup.Disabled if not opt.state & QStyle.StateFlag.State_Enabled
                 else QPalette.ColorGroup.Active if opt.state & QStyle.StateFlag.State_Active
                 else QPalette.ColorGroup.Inactive)
        painter.save()
        try:
            painter.setClipRect(opt.rect, Qt.ClipOperation.IntersectClip)
            painter.setPen(opt.palette.color(group, role))
            layout.draw(painter, QPointF(opt.rect.x() + _TITLE_X_PAD,
                                         opt.rect.y() + _TITLE_Y_PAD))
        finally:
            painter.restore()


class _ResultList(QListWidget):
    def __init__(self) -> None:
        super().__init__()
        self._layout_width = -1
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(False)
        self.setWordWrap(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setItemDelegate(_TitleDelegate(self))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # Rows follow the viewport, not vice versa.
        return QSize(120, 60)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(240, 120)

    def viewportEvent(self, event):  # noqa: N802
        result = super().viewportEvent(event)
        # A scrollbar appearing/disappearing can resize only the viewport.
        # Coalesce relayout at event boundary with the actual new width.
        if event.type() == QEvent.Type.Resize and hasattr(self, "_layout_width"):
            width = self.viewport().width()
            if width != self._layout_width:
                self._layout_width = width
                self.scheduleDelayedItemsLayout()
        return result

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if (event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange)
                and hasattr(self, "_layout_width")):
            self.scheduleDelayedItemsLayout()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()  # Selection is not the explicit Go control.
            return
        if event.modifiers() == Qt.KeyboardModifier.NoModifier and key in (
                Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Home, Qt.Key.Key_End,
                Qt.Key.Key_PageUp, Qt.Key.Key_PageDown, Qt.Key.Key_Space):
            # Qt can assign a current row on focus without selecting it.
            # At a one-row boundary, Down may not change selection either.
            # An explicit navigation/Space key selects, never accepts.
            if key != Qt.Key.Key_Space:
                super().keyPressEvent(event)
            item = self.currentItem()
            if item is None and self.count():
                item = self.item(0)
            if item is not None and not item.isSelected():
                self.setCurrentItem(item, QItemSelectionModel.SelectionFlag.ClearAndSelect)
            event.accept()
            return
        super().keyPressEvent(event)


class _DescriptionScroll(QScrollArea):
    """Stable viewport hints, independent of the selected description height."""

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(120, 56)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(240, 92)


class DiagnosticIndexDialog(QDialog):
    def __init__(self, entries: tuple[IndexEntry, ...], parent=None) -> None:
        super().__init__(parent)
        # Fixed curated IDs only; do not allow an arbitrary destination.
        self._entries = entries if tuple(e.item_id for e in entries) == INDEX_IDS else ()
        self._by_id = {entry.item_id: entry for entry in self._entries}
        self._visible_ids = frozenset()
        self._chosen_id: str | None = None
        self._filter_epoch = 0
        self.setWindowTitle(t("diagnostic_index.title"))
        layout = QVBoxLayout(self)
        # Compact vertical whitespace, not reduced content or font sizes.
        # Keep the full natural hint/count plus both independent scroll panes.
        layout.setContentsMargins(6, 3, 6, 3)
        layout.setSpacing(2)
        self.hint = _GuideText()
        self.hint.setText(t("diagnostic_index.hint"))
        layout.addWidget(self.hint)
        search_row = QHBoxLayout()
        search_row.setSpacing(4)
        self.search_label = QLabel(t("diagnostic_index.search_label"))
        self.search_label.setTextFormat(Qt.TextFormat.PlainText)
        self.search = _SearchInput()
        self.search.setMaxLength(QUERY_LIMIT)
        self.search.setAcceptDrops(False)
        self.search.setPlaceholderText(t("diagnostic_index.search_placeholder"))
        self.search.setAccessibleName(t("diagnostic_index.search_label"))
        self.search.setAccessibleDescription(t("diagnostic_index.search_placeholder"))
        self.search.setClearButtonEnabled(True)
        self.search_label.setBuddy(self.search)
        search_row.addWidget(self.search_label)
        search_row.addWidget(self.search, 1)
        layout.addLayout(search_row)
        self.count = _GuideText()
        layout.addWidget(self.count)
        self.results = _ResultList()
        self.results.setAccessibleName(t("diagnostic_index.results"))
        self.results.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.results.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.results.setTabKeyNavigation(False)
        self.results.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop)
        self.results.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.results.setSortingEnabled(False)
        self.results.setMinimumHeight(60)
        layout.addWidget(self.results, 2)
        self.description = _GuideText()
        self.description_scroll = _DescriptionScroll()
        self.description_scroll.setWidgetResizable(True)
        self.description_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.description_scroll.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.description_scroll.setAccessibleName(t("diagnostic_index.select_hint"))
        self.description_scroll.setMinimumHeight(56)
        self.description_scroll.setWidget(self.description)
        layout.addWidget(self.description_scroll, 1)
        actions = QHBoxLayout()
        actions.setSpacing(4)
        self.btn_go = QPushButton(t("diagnostic_index.go"))
        self.btn_close = QPushButton(t("btn.close"))
        for button in (self.btn_go, self.btn_close):
            button.setObjectName("Ghost")
            # Two actions must fit side by side at enlarged fonts. Retain
            # their native font, vertical padding and focus styling; reduce
            # only the surplus horizontal padding of this local action row.
            button.setStyleSheet("padding-left: 12px; padding-right: 12px;")
            button.setAutoDefault(False)
            button.setDefault(False)
            actions.addWidget(button)
        layout.addLayout(actions)
        self.search.textChanged.connect(self._rebuild)
        self.results.itemSelectionChanged.connect(self._refresh_selection)
        self.btn_go.clicked.connect(self._go)
        self.btn_close.clicked.connect(self.reject)
        self.setTabOrder(self.search, self.results)
        self.setTabOrder(self.results, self.description_scroll)
        self.setTabOrder(self.description_scroll, self.btn_go)
        self.setTabOrder(self.btn_go, self.btn_close)
        self._rebuild()
        self.search.setFocus(Qt.FocusReason.OtherFocusReason)
        self.resize(570, 460)

    @property
    def chosen_id(self) -> str | None:
        return self._chosen_id

    def _selected(self) -> str | None:
        item = self.results.currentItem()
        if item is None or not item.isSelected():
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return value if type(value) is str and value in self._visible_ids and value in self._by_id else None

    def _rebuild(self) -> None:
        self._filter_epoch += 1
        epoch = self._filter_epoch
        self._chosen_id = None
        visible = filter_entries(self._entries, self.search.text())
        self._visible_ids = frozenset(entry.item_id for entry in visible)
        prior = self.results.blockSignals(True)
        try:
            self.results.clear()
            for entry in visible:
                if self._filter_epoch != epoch:
                    return
                item = QListWidgetItem(entry.title)
                item.setData(Qt.ItemDataRole.UserRole, entry.item_id)
                self.results.addItem(item)
            if self._filter_epoch != epoch:
                return
            self.results.setCurrentRow(-1)
            self.results.clearSelection()
        finally:
            self.results.blockSignals(prior)
        if self._filter_epoch != epoch:
            return
        self.count.setText(t("diagnostic_index.count", count=len(visible)) if visible
                           else t("diagnostic_index.no_results"))
        if self._filter_epoch == epoch:
            self._refresh_selection()

    def _refresh_selection(self) -> None:
        epoch = self._filter_epoch
        self._chosen_id = None
        selected = self._selected()
        self.btn_go.setEnabled(selected is not None)
        if self._filter_epoch == epoch and self._selected() == selected:
            description = (self._by_id[selected].description if selected is not None
                           else t("diagnostic_index.select_hint"))
            self.description.setText(description)
            if self._filter_epoch == epoch and self._selected() == selected:
                self.description_scroll.setAccessibleName(description)
                if self._filter_epoch == epoch and self._selected() == selected:
                    self.description_scroll.verticalScrollBar().setValue(0)

    def _go(self) -> None:
        selected = self._selected()
        if selected is None or not self.btn_go.isEnabled():
            return
        self._chosen_id = selected
        self.accept()

    def accept(self) -> None:
        # An Enter in the search field, direct dialog accept or a selection
        # change is not Go. Only the explicit Go control sets the receipt.
        if self._chosen_id is not None and self._selected() == self._chosen_id:
            super().accept()

    def reject(self) -> None:
        self._chosen_id = None
        super().reject()
