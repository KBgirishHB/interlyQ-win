"""Live Meeting setup: the template filled in before listening starts.

Its tabs become the model's memory for the meeting (see core.ai_engine.meeting_brief).
"""
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QTabWidget,
                               QVBoxLayout, QWidget)

# (config key, tab title, hint above the box, grey example inside the empty box)
TABS = [
    ("topic", "Topic", "What is this meeting about?",
     "Network team review of our SD-WAN rollout and branch connectivity."),
    ("terms", "Key terms",
     "Terms and acronyms that will come up. For words that get misheard, add a line:  TERM = heard as",
     "SD-WAN, MPLS, BGP, OSPF, FortiGate, IPsec, IKEv2\nSD-WAN = SSB Bank, SD VAN"),
    ("examples", "Real-life examples",
     "Real projects to use as examples: company · location · what was done (one per line).",
     "Acme Logistics, Bengaluru: site-to-site VPN between HQ and the Pune warehouse on FortiGate, "
     "IPsec IKEv2\nAcme Logistics, Chennai: SD-WAN on 12 branches, replaced MPLS, cut WAN cost by 30%"),
    ("roles", "Roles && Responsibilities",
     "Your roles and responsibilities: title, company, years, what you own and handle.",
     "Network Engineer, Acme Logistics (2023–now):\n- Design and run SD-WAN for 12 branches\n"
     "- FortiGate firewall policies and IPsec site-to-site VPNs\n- L2/L3 escalations and change management"),
    ("role", "My role", "One line: how you want to sound in this meeting.",
     "Hands-on network engineer who configured these systems."),
]


class MeetingSetupDialog(QDialog):
    def __init__(self, parent=None, profile=None, starting=True):
        super().__init__(parent)
        self.setWindowTitle("Live Meeting setup")
        self.setMinimumSize(460, 360)
        self.fields = {}
        profile = profile or {}
        tabs = QTabWidget()
        for key, title, hint, example in TABS:
            page = QWidget()
            box = QVBoxLayout(page)
            label = QLabel(hint)
            label.setWordWrap(True)
            edit = QPlainTextEdit()
            edit.setPlaceholderText("Example:\n" + example)
            edit.setPlainText(profile.get(key, ""))
            box.addWidget(label)
            box.addWidget(edit)
            tabs.addTab(page, title)
            self.fields[key] = edit
        note = QLabel("Everything here is kept for next time and is sent only to your own model. "
                      "Empty tabs are skipped.")
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Start Live Meeting" if starting else "Save")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(note)
        layout.addWidget(buttons)
        self.tabs = tabs

    def values(self):
        return {key: edit.toPlainText().strip() for key, edit in self.fields.items()}
