"""Global dark studio QSS theme inspired by ApowerREC & modern video tools."""

DARK_DIALOG_QSS = """
QDialog, QWidget#EditorRoot {
    background-color: #1C1E23;
    color: #E8EBF0;
    font-family: "Microsoft JhengHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel {
    color: #E2E6EE;
    background: transparent;
}
QGroupBox {
    border: 1px solid #30343E;
    border-radius: 8px;
    margin-top: 12px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #93C5FD;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
}
QPushButton {
    background-color: #2A2D36;
    color: #E8EBF0;
    border: 1px solid #3A3E4A;
    border-radius: 6px;
    padding: 6px 14px;
}
QPushButton:hover {
    background-color: #353946;
    border-color: #4D5364;
}
QPushButton:pressed {
    background-color: #23262E;
}
QPushButton#PrimaryBtn {
    background-color: #00A8E8;
    color: #FFFFFF;
    border: none;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #19B8F5;
}
QPushButton#DangerBtn {
    background-color: #DC2626;
    color: #FFFFFF;
    border: none;
    font-weight: 600;
}
QPushButton#DangerBtn:hover {
    background-color: #EF4444;
}
QComboBox, QSpinBox, QLineEdit {
    background-color: #262932;
    color: #ECEFF4;
    border: 1px solid #3A3E4A;
    border-radius: 6px;
    padding: 5px 8px;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QCheckBox {
    spacing: 8px;
    color: #E2E6EE;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #30343E;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #00C2FF;
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
QSlider::sub-page:horizontal {
    background: #00A8E8;
    border-radius: 3px;
}
QTableWidget, QListWidget, QTreeView, QListView {
    background-color: #22252C;
    color: #E8EBF0;
    border: 1px solid #30343E;
    border-radius: 8px;
    gridline-color: #2E323C;
    selection-background-color: #1E3A5F;
    selection-color: #FFFFFF;
}
QHeaderView::section {
    background-color: #282B34;
    color: #A0A8B8;
    border: none;
    border-bottom: 1px solid #343844;
    padding: 6px;
    font-weight: 600;
}
QMenu {
    background-color: #24272F;
    color: #ECEFF4;
    border: 1px solid #3B404D;
    border-radius: 8px;
    padding: 6px;
}
QMenu::item {
    padding: 7px 22px 7px 14px;
    border-radius: 5px;
}
QMenu::item:selected {
    background-color: #0088C2;
    color: #FFFFFF;
}
QMenu::separator {
    height: 1px;
    background: #353945;
    margin: 4px 8px;
}
QProgressBar {
    background-color: #2A2D36;
    border: 1px solid #3A3E4A;
    border-radius: 6px;
    text-align: center;
    color: #FFFFFF;
    height: 20px;
}
QProgressBar::chunk {
    background-color: #00B4F0;
    border-radius: 5px;
}
"""
