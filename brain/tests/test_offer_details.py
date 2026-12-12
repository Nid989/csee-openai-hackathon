from brain.server import offer_estimate, step_chips

TOKENS = [
    "spreadsheet|copy|cell:<Name>",
    "browser|click|textfield:search-input",
    "browser|paste|textfield:search-input",
    "browser|click|button:message-button",
    "browser|text_commit|textfield:message-input",
    "browser|click|button:send-button",
    "browser|outcome|outcome:verified",
    "spreadsheet|text_commit|cell:<Status>",
]


def test_step_chips_name_the_routine_in_four_steps():
    labels = [c["label"] for c in step_chips(TOKENS)]
    assert labels == ["Copy Name", "Paste", "Send"]
    assert step_chips(TOKENS)[0]["app"] == "sheet"


def test_offer_estimate_compares_hand_and_pet_time():
    assert offer_estimate(90, 8) == {"byHandMin": 12, "petMin": 1}
    assert offer_estimate(None, 8) is None
    assert offer_estimate(90, 0) is None
