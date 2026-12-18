"""No source file of the client holds a login that is written out: a call that logs in with a literal password.

A component that nothing imported (`frontend/src/components/auth/AuthDebug.js`) held a made-up login for development,
a name and a password as literals, and a button that sent them. The component has left. This test reads every source
file of the client, the tests left out, and holds two things: the file is not there, and no file passes a literal
password to a call that logs in or registers. A message of a form ("Password is required") is no such call.
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

SRC = Path(settings.BASE_DIR).parent / "frontend" / "src"
#: a call of `login(` or `register(` whose argument, within its first lines, gives `password` a literal that is not empty
A_WRITTEN_LOGIN = re.compile(r"""\b(?:login|register|signIn|signUp)\s*\(\s*\{[^}]{0,400}?\bpassword\s*:\s*(['"`])(?:(?!\1).)+\1""", re.S)


def sources():
    for path in sorted(SRC.rglob("*")):
        if path.suffix not in (".js", ".jsx", ".ts", ".tsx"):
            continue
        if "__tests__" in path.parts or "__mocks__" in path.parts or ".test." in path.name:
            continue
        yield path


class NoLoginIsWrittenIntoTheClientTest(SimpleTestCase):

    def test_the_component_with_the_made_up_login_is_gone(self):
        self.assertFalse((SRC / "components" / "auth" / "AuthDebug.js").exists())
        for path in sources():
            self.assertNotIn("AuthDebug", path.read_text(encoding="utf-8", errors="replace"), path.name)

    def test_no_source_file_logs_in_with_a_literal_password(self):
        read = 0
        for path in sources():
            read += 1
            found = A_WRITTEN_LOGIN.search(path.read_text(encoding="utf-8", errors="replace"))
            self.assertIsNone(found, f"{path.relative_to(SRC)} logs in with a password that is written into the code")
        self.assertGreater(read, 500)

    def test_the_pattern_finds_such_a_call_and_leaves_a_message_alone(self):
        self.assertIsNotNone(A_WRITTEN_LOGIN.search("await login({\n  username: 'someone@example.org',\n  password: 'something'\n});"))
        self.assertIsNotNone(A_WRITTEN_LOGIN.search('register({ email, password: "something" })'))
        self.assertIsNone(A_WRITTEN_LOGIN.search("await login({ username, password });"))
        self.assertIsNone(A_WRITTEN_LOGIN.search("const errors = { password: 'Password is required' };"))
        self.assertIsNone(A_WRITTEN_LOGIN.search("login({ username: name, password: '' })"))
