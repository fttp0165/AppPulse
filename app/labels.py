"""畫面上的中文標籤。值(bug、new…)定義在 app/models.py。"""

KIND_LABELS = {"bug": "問題回報", "feature": "功能需求"}
STATUS_LABELS = {"new": "新回報", "in_progress": "處理中", "done": "已完成", "wontfix": "不處理"}
# Bootstrap 的徽章顏色
STATUS_BADGES = {"new": "primary", "in_progress": "warning", "done": "success", "wontfix": "secondary"}
