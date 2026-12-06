"""
Unit tests for the _collect, _validate and _advance methods of Form.
"""

from truenas_tui.tui.forms import (
    BoolField,
    ChoiceField,
    Form,
    FormField,
    IntField,
    ListField,
    SectionField,
)


def test_collect_plain_field(stdscr):
    fields = [FormField(key="name", label="Name", value="hello")]
    form = Form(stdscr, "Test", fields)
    result = form._collect()
    assert result == {"name": "hello"}


def test_collect_bool_field_true(stdscr):
    fields = [BoolField(key="flag", label="Flag", value=True)]
    form = Form(stdscr, "Test", fields)
    result = form._collect()
    assert result["flag"] is True


def test_collect_bool_field_false(stdscr):
    fields = [BoolField(key="flag", label="Flag", value=False)]
    form = Form(stdscr, "Test", fields)
    result = form._collect()
    assert result["flag"] is False


def test_collect_choice_field(stdscr):
    fields = [
        ChoiceField(
            key="proto", label="Protocol", choices=["TCP", "UDP", "ICMP"], value=1
        )
    ]
    form = Form(stdscr, "Test", fields)
    result = form._collect()
    assert result["proto"] == "UDP"


def test_collect_choice_field_empty_choices(stdscr):
    fields = [ChoiceField(key="proto", label="Protocol", choices=[], value=0)]
    form = Form(stdscr, "Test", fields)
    result = form._collect()
    assert result["proto"] == ""


def test_collect_int_field_valid(stdscr):
    fields = [IntField(key="mtu", label="MTU", value=1500)]
    form = Form(stdscr, "Test", fields)
    result = form._collect()
    assert result["mtu"] == 1500


def test_collect_int_field_zero(stdscr):
    fields = [IntField(key="mtu", label="MTU", value=0)]
    form = Form(stdscr, "Test", fields)
    # value=0 → buf=['0'] → int('0') = 0
    result = form._collect()
    assert result["mtu"] == 0


def test_collect_int_field_invalid_string(stdscr):
    fields = [IntField(key="mtu", label="MTU", value=0)]
    form = Form(stdscr, "Test", fields)
    # Manually corrupt the buffer to an invalid value
    form._state[0] = list("abc")
    result = form._collect()
    assert result["mtu"] == "abc"  # invalid; _validate will catch it


def test_collect_int_field_empty_buffer(stdscr):
    fields = [IntField(key="mtu", label="MTU", value=0)]
    form = Form(stdscr, "Test", fields)
    form._state[0] = []  # cleared
    result = form._collect()
    assert result["mtu"] == 0  # empty str → 0


def test_collect_skips_section_field(stdscr):
    fields = [
        SectionField(key="", label="Section"),
        FormField(key="name", label="Name", value="val"),
    ]
    form = Form(stdscr, "Test", fields)
    result = form._collect()
    assert "" not in result  # section key not included
    assert result == {"name": "val"}


def test_collect_list_field(stdscr):
    fields = [ListField(key="items", label="Items", value=["a", "b", "c"])]
    form = Form(stdscr, "Test", fields)
    result = form._collect()
    assert result["items"] == ["a", "b", "c"]


def test_collect_list_field_empty(stdscr):
    fields = [ListField(key="items", label="Items", value=[])]
    form = Form(stdscr, "Test", fields)
    result = form._collect()
    assert result["items"] == []


def test_collect_multiple_fields(stdscr):
    fields = [
        FormField(key="host", label="Host", value="nas1"),
        BoolField(key="dhcp", label="DHCP", value=True),
        IntField(key="port", label="Port", value=80),
    ]
    form = Form(stdscr, "Test", fields)
    result = form._collect()
    assert result == {"host": "nas1", "dhcp": True, "port": 80}


def test_validate_all_ok(stdscr):
    fields = [FormField(key="name", label="Name", value="hello")]
    form = Form(stdscr, "Test", fields)
    err = form._validate({"name": "hello"})
    assert err == ""


def test_validate_int_below_min(stdscr):
    fields = [IntField(key="mtu", label="MTU", value=100, min_val=68, max_val=9000)]
    form = Form(stdscr, "Test", fields)
    err = form._validate({"mtu": 50})
    assert err != ""
    assert "68" in err


def test_validate_int_above_max(stdscr):
    fields = [IntField(key="mtu", label="MTU", value=100, min_val=68, max_val=9000)]
    form = Form(stdscr, "Test", fields)
    err = form._validate({"mtu": 9001})
    assert err != ""
    assert "9000" in err


def test_validate_int_not_an_int(stdscr):
    fields = [IntField(key="mtu", label="MTU", value=0)]
    form = Form(stdscr, "Test", fields)
    err = form._validate({"mtu": "bad"})
    assert err != ""
    assert "whole number" in err.lower() or "number" in err.lower()


def test_validate_int_within_bounds(stdscr):
    fields = [IntField(key="mtu", label="MTU", value=1500, min_val=68, max_val=9000)]
    form = Form(stdscr, "Test", fields)
    err = form._validate({"mtu": 1500})
    assert err == ""


def test_validate_custom_validator_returns_error(stdscr):

    def validator(v):
        return "Must not be empty" if not v else None

    fields = [FormField(key="name", label="Name", value="", validator=validator)]
    form = Form(stdscr, "Test", fields)
    err = form._validate({"name": ""})
    assert err == "Must not be empty"


def test_validate_custom_validator_passes(stdscr):

    def validator(v):
        return None

    fields = [FormField(key="name", label="Name", value="ok", validator=validator)]
    form = Form(stdscr, "Test", fields)
    err = form._validate({"name": "ok"})
    assert err == ""


def test_validate_skips_section_field(stdscr):
    fields = [
        SectionField(key="", label="Section"),
        IntField(key="n", label="N", value=5, min_val=1),
    ]
    form = Form(stdscr, "Test", fields)
    err = form._validate({"n": 5})
    assert err == ""


def test_advance_forward_basic(stdscr):
    fields = [
        FormField(key="a", label="A", value=""),
        FormField(key="b", label="B", value=""),
    ]
    form = Form(stdscr, "Test", fields)
    # n_items = 4 (2 fields + Save + Cancel)
    assert form._advance(0, +1) == 1
    assert form._advance(1, +1) == 2  # SAVE_IDX
    assert form._advance(2, +1) == 3  # CANCEL_IDX
    assert form._advance(3, +1) == 0  # wraps to field 0


def test_advance_backward_basic(stdscr):
    fields = [
        FormField(key="a", label="A", value=""),
        FormField(key="b", label="B", value=""),
    ]
    form = Form(stdscr, "Test", fields)
    assert form._advance(1, -1) == 0
    assert form._advance(0, -1) == 3  # CANCEL_IDX (wraps)


def test_advance_skips_section_forward(stdscr):
    fields = [
        SectionField(key="", label="Section"),
        FormField(key="name", label="Name", value="val"),
    ]
    form = Form(stdscr, "Test", fields)
    # Cancel (idx=3) advances +1 → wraps to 0 (SectionField), skips → 1 (FormField)
    assert form._advance(3, +1) == 1


def test_advance_skips_section_backward(stdscr):
    fields = [
        FormField(key="a", label="A", value=""),
        SectionField(key="", label="S"),
        FormField(key="b", label="B", value=""),
    ]
    form = Form(stdscr, "Test", fields)
    # From field b (idx=2), go backward: 1 is SectionField → skip → 0 (FormField a)
    assert form._advance(2, -1) == 0


def test_advance_wraps_around(stdscr):
    fields = [FormField(key="name", label="Name", value="")]
    form = Form(stdscr, "Test", fields)
    # n_items = 3 (1 field + Save + Cancel)
    # From Cancel (2), +1 → 0 (FormField, not Section) → returns 0
    assert form._advance(2, +1) == 0
