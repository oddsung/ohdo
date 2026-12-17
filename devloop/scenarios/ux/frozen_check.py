"""빌드된 브리지(dist/ohdo-bridge)의 코드 실행기에서 생성 코드용 라이브러리가 실제로 동작하는지 확인.

    .venv/Scripts/python.exe -X utf8 devloop/scenarios/ux/frozen_check.py [ohdo-bridge.exe]

설치된 PC 에는 빌드에 든 모듈이 전부이므로, import 만이 아니라 파일을 만들고 다시 읽어 본다 (가짜 자료).
크롬은 창 없이 띄운다. 워드가 있으면 새 인스턴스로 PDF 변환까지 본다.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from core.automation_shim import AUTOMATION_HELPERS_SRC  # noqa: E402
from core.execution_kernel import ExecutionKernel  # noqa: E402

CASES = {
    "엑셀·pandas": """
import pandas as pd, openpyxl
append_rows('a.xlsx', [{'이름': '김하나', '점수': 90}, {'이름': '이두리', '점수': 80}])
assert pd.read_excel('a.xlsx')['점수'].sum() == 170
pd.DataFrame({'x': [1]}).to_excel('b.xlsx', engine='xlsxwriter')""",
    "워드": """
from docx import Document
d = Document(); d.add_heading('수료증', 0); d.add_paragraph('성명 {{이름}}'); fill_placeholders(d, {'이름': '김하나'}); d.save('a.docx')
assert '성명 김하나' in [p.text for p in Document('a.docx').paragraphs]""",
    "파워포인트": """
from pptx import Presentation
p = Presentation(); p.slides.add_slide(p.slide_layouts[0]).shapes.title.text = '{{이름}} 님'
fill_slides(p, [{'이름': '가'}, {'이름': '나'}]); p.save('a.pptx')
assert [s.shapes.title.text for s in Presentation('a.pptx').slides] == ['가 님', '나 님']""",
    "PDF 만들기·읽기": """
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Table
from reportlab.graphics.barcode import qr
pdfmetrics.registerFont(TTFont('m', r'C:/Windows/Fonts/malgun.ttf'))
c = canvas.Canvas('a.pdf'); c.setFont('m', 12); c.drawString(50, 700, '합계 1,650,000원'); c.save()
import pdfplumber, pypdf
with pdfplumber.open('a.pdf') as f:
    assert '합계 1,650,000원' in f.pages[0].extract_text()
    f.pages[0].to_image().save('a.png')
assert '합계' in pypdf.PdfReader('a.pdf').pages[0].extract_text()""",
    "메일·표준 라이브러리": """
import smtplib, imaplib, csv, sqlite3, zipfile, ftplib, statistics, difflib, calendar, locale, winreg, xml.dom.minidom, zoneinfo
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from email.message import EmailMessage
m = EmailMessage(); m['Subject'] = '안내'; m.set_content('본문'); open('a.eml', 'wb').write(bytes(m))""",
    "크롬": """
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait
o = Options(); o.add_argument('--headless=new'); driver = webdriver.Chrome(options=o)
try:
    driver.get('data:text/html;charset=utf-8,<label>이름 <input id=q></label>')
    fill_form(driver, {'이름': '김하나'})
    ActionChains(driver).move_to_element(driver.find_element(By.ID, 'q')).perform()
finally:
    driver.quit()""",
    "웹 요청·화면 자동화": "import requests, lxml.html, pyautogui, pyperclip, pywinauto, uiautomation, PIL.ImageGrab, cv2, numpy",
    "워드로 PDF 변환": """
import os, win32com.client
try:
    w = win32com.client.DispatchEx('Word.Application')
except Exception as e:
    print('건너뜀 — 워드를 쓸 수 없음', type(e).__name__)
else:
    try:
        d = w.Documents.Open(os.path.abspath('a.docx'), ReadOnly=True); d.SaveAs(os.path.abspath('c.pdf'), FileFormat=17); d.Close(False)
    finally:
        w.Quit()
    assert os.path.getsize('c.pdf') > 1000""",
}


def main(exe: Path) -> int:
    sys.frozen, sys.executable = True, str(exe)  # 앱과 같은 방식(--run-kernel-worker)으로 띄운다
    kernel = ExecutionKernel(python_exe=str(exe))
    kernel.start()
    failed = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        try:
            kernel.execute_block(AUTOMATION_HELPERS_SRC, timeout=60)
            r = kernel.execute_block(f"import os, sys\nos.chdir(r'{tmp}')\nprint(sys.executable, sys.frozen)", timeout=60)
            print(r.success, (r.output or r.error or "").strip()[-200:])
            for name, code in CASES.items():
                r = kernel.execute_block(code, timeout=120)
                failed += not r.success
                print("PASS" if r.success else "FAIL", name, (r.output if r.success else r.error or "").strip()[-250:])
            kernel.execute_block("import os; os.chdir('C:/')", timeout=20)
        finally:
            kernel.stop()
    return failed


if __name__ == "__main__":
    default = ROOT / "dist" / "ohdo-bridge" / "ohdo-bridge.exe"
    sys.exit(main(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else default))
