"""Small labeled starter dataset for the ML models.

Each row: (text, validity, priority)
  validity = "valid"   -> a real software defect
             "invalid" -> question, feature request, spam, "works for me", ...
  priority is only meaningful for valid rows.
Bugs that users later mark valid / invalid in the app are added on top of this.
"""

SEED_DATA = [
    # ---- valid, high priority: crashes, data loss, security, payments ----
    ("App crashes when I click the save button", "valid", "high"),
    ("Application crash on startup after update, error exception thrown", "valid", "high"),
    ("Login fails with 500 internal server error", "valid", "high"),
    ("All user data lost after page refresh", "valid", "high"),
    ("Payment is charged twice when pressing pay", "valid", "high"),
    ("Password visible in plain text in the logs security leak", "valid", "high"),
    ("Database connection timeout causes data loss", "valid", "high"),
    ("Server returns error 500 and crashes on file upload", "valid", "high"),
    ("Users can see other users private data security vulnerability", "valid", "high"),
    ("App freezes and crashes when uploading large file", "valid", "high"),
    # ---- valid, medium priority: wrong behaviour, slow, broken feature ----
    ("Search returns wrong results for names with spaces", "valid", "medium"),
    ("Filter by status does not work after adding new bug", "valid", "medium"),
    ("Page loads very slow when there are many items", "valid", "medium"),
    ("Date is shown in the wrong timezone on reports", "valid", "medium"),
    ("Export to CSV produces broken file with missing columns", "valid", "medium"),
    ("Notification email is not sent when status changes", "valid", "medium"),
    ("Counter of open bugs shows wrong number", "valid", "medium"),
    ("Sorting by priority is incorrect after edit", "valid", "medium"),
    ("Error message appears when saving form with valid input", "valid", "medium"),
    ("Image does not load on profile page broken link", "valid", "medium"),
    # ---- valid, low priority: cosmetic ----
    ("Typo in the footer text", "valid", "low"),
    ("Button is misaligned by a few pixels on settings page", "valid", "low"),
    ("Wrong icon color in dark theme", "valid", "low"),
    ("Spelling mistake on the about page", "valid", "low"),
    ("Tooltip text is cut off on small screens", "valid", "low"),
    ("Font size inconsistent in table header", "valid", "low"),
    ("Logo looks blurry on retina display", "valid", "low"),
    ("Extra space between label and input field", "valid", "low"),
    # ---- invalid: not a bug ----
    ("How do I change my password", "invalid", "low"),
    ("Please add dark mode feature request", "invalid", "low"),
    ("It would be nice to have export to PDF feature", "invalid", "low"),
    ("Works fine for me, cannot reproduce", "invalid", "low"),
    ("test test test", "invalid", "low"),
    ("asdf qwerty", "invalid", "low"),
    ("Can you help me install the program on my computer", "invalid", "low"),
    ("I think the colors should be more beautiful, just my opinion", "invalid", "low"),
    ("Question: where can I find the user manual", "invalid", "low"),
    ("Suggestion: add more themes and emojis", "invalid", "low"),
    ("hello is anyone there", "invalid", "low"),
    ("Thank you for the great app", "invalid", "low"),
    ("Feature request: integrate with Slack", "invalid", "low"),
    ("How to use the filter, please explain", "invalid", "low"),
    ("I want a new feature for calendar view", "invalid", "low"),
    ("Not a bug, it was my internet connection", "invalid", "low"),
]
