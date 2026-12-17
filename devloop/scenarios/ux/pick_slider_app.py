"""요소 선택 드래그 테스트용 데스크톱 앱 — 슬라이더를 놓으면 값을 파일에 쓴다 (테스트 전용)."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QSlider, QVBoxLayout, QWidget

out = Path(sys.argv[1])
app = QApplication(sys.argv[:1])
win = QWidget()
win.setWindowTitle("음량 조절 테스트")
label = QLabel("음량: 0")
slider = QSlider(Qt.Orientation.Horizontal)
slider.setObjectName("volumeSlider")
slider.setAccessibleName("음량")
slider.setRange(0, 100)
slider.valueChanged.connect(lambda v: label.setText(f"음량: {v}"))
slider.sliderReleased.connect(lambda: out.write_text(str(slider.value()), encoding="utf-8"))
box = QVBoxLayout(win)
box.addWidget(label)
box.addWidget(slider)
win.resize(520, 140)
win.move(300, 300)
win.show()
sys.exit(app.exec())
