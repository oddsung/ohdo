# SPDX-License-Identifier: AGPL-3.0-or-later
"""import 이름 → pip 설치 이름 (자동 설치와 내보내기 requirements.txt 가 함께 쓴다).

이름이 다른 패키지를 빠뜨리면 PyPI 의 엉뚱한 동명 패키지를 설치하게 된다 (예: docx).
"""

PIP_NAMES = {
    "cv2": "opencv-python",
    "PIL": "Pillow",
    "pil": "Pillow",
    "bs4": "beautifulsoup4",
    "yaml": "PyYAML",
    "sklearn": "scikit-learn",
    "dotenv": "python-dotenv",
    "win32com": "pywin32",
    "win32api": "pywin32",
    "win32con": "pywin32",
    "win32gui": "pywin32",
    "win32process": "pywin32",
    "win32clipboard": "pywin32",
    "pythoncom": "pywin32",
    "webdriver_manager": "webdriver-manager",
    "docx": "python-docx",
    "pptx": "python-pptx",
    "fitz": "PyMuPDF",
    "pdfminer": "pdfminer.six",
    "dateutil": "python-dateutil",
}
