from assay.validator.fetch import code_fingerprint

CODE = '''"""Hunter."""
import json


def f(x):
    """Doc."""
    return json.dumps(x)  # comment
'''


def fp(tmp_path, name, text):
    d = tmp_path / name
    d.mkdir()
    (d / "hunt.py").write_text(text)
    return code_fingerprint(d)


def test_formatting_comments_and_docstrings_do_not_matter(tmp_path):
    a = fp(tmp_path, "a", CODE)
    b = fp(tmp_path, "b", CODE.replace("# comment", "# totally original").replace('"""Doc."""', '"""Mine!"""')
           .replace("return json.dumps(x)", "return   json.dumps( x )") + "\n\n\n")
    assert a == b


def test_real_changes_do_matter(tmp_path):
    assert fp(tmp_path, "a", CODE) != fp(tmp_path, "b", CODE.replace("json.dumps(x)", "json.dumps(x, indent=1)"))


RENAMED = '''import json as js


class Box:
    def __init__(self, v):
        self.value = v


def g(item, retries=2):
    b = Box(item)
    try:
        return js.dumps(b.value)
    except ValueError as err:
        return str(err) * retries


print(g(1, retries=3))
'''


def test_renamed_identifiers_do_not_matter(tmp_path):
    other = (RENAMED.replace("as js", "as jj").replace("js.", "jj.").replace("Box", "Holder").replace("value", "payload")
             .replace("item", "thing").replace("retries", "tries").replace("err", "e")
             .replace("def g", "def h").replace("g(1", "h(1").replace(" b ", " hb ").replace("b.", "hb.")
             .replace("(b)", "(hb)").replace("self.", "me.").replace("(self,", "(me,"))
    assert other != RENAMED
    assert fp(tmp_path, "a", RENAMED) == fp(tmp_path, "b", other)


def test_library_names_still_matter(tmp_path):
    assert fp(tmp_path, "a", RENAMED) != fp(tmp_path, "b", RENAMED.replace("js.dumps", "js.loads"))
    assert fp(tmp_path, "c", RENAMED) != fp(tmp_path, "d", RENAMED.replace("ValueError", "KeyError"))
    assert fp(tmp_path, "e", RENAMED) != fp(tmp_path, "f", RENAMED.replace("print(", "repr("))


def test_shipped_copycat_is_caught_and_baseline_is_distinct():
    from pathlib import Path

    hunters = Path(__file__).resolve().parents[2] / "hunters"
    assert code_fingerprint(hunters / "repeat") == code_fingerprint(hunters / "repeat_copy")
    assert code_fingerprint(hunters / "repeat") != code_fingerprint(hunters / "naive")
