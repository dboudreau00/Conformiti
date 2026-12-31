import re

from rest_framework.exceptions import ParseError
from rest_framework.parsers import JSONParser

# A surrogate code point left on its own. JSON may spell one (\ud800); a well-formed pair is decoded to the one
# character it stands for, so anything this matches is half of a character.
LONE_SURROGATE = re.compile("[\ud800-\udfff]")

#: Deeper than any body a screen or a script sends. Past it a body is refused as nested too deeply whatever the
#: interpreter could parse: Python 3.14 parses far deeper than earlier releases, and code after the parser walks it.
MAX_DEPTH = 100


def nested_too_deeply(data, limit=MAX_DEPTH):
    """True when the lists and objects in ``data`` nest more than ``limit`` deep. Walked without recursion."""
    pending = [(data, 1)]
    while pending:
        value, depth = pending.pop()
        if isinstance(value, dict):
            children = value.values()
        elif isinstance(value, list):
            children = value
        else:
            continue
        if depth > limit:
            return True
        pending.extend((child, depth + 1) for child in children)
    return False


def without_lone_surrogates(data):
    """``data`` with every lone surrogate removed from its strings and keys, walked without recursion: the parser has
    just accepted a body nested as deep as the interpreter allows."""
    holder = [data]
    pending = [(holder, 0)]
    while pending:
        container, key = pending.pop()
        value = container[key]
        if isinstance(value, str):
            container[key] = LONE_SURROGATE.sub("", value)
        elif isinstance(value, list):
            pending.extend((value, i) for i in range(len(value)))
        elif isinstance(value, dict):
            cleaned = {LONE_SURROGATE.sub("", k) if isinstance(k, str) else k: v for k, v in value.items()}
            container[key] = cleaned
            pending.extend((cleaned, k) for k in cleaned)
    return holder[0]


class ObjectJSONParser(JSONParser):
    """JSON whose top level must be an object: endpoints read ``request.data.get``, so anything else is a 400 here
    (code ``bad_body``, the wording Conformiti Pro's routes use).

    Two things no view should have to handle are settled here, once. A body nested deeper than ``MAX_DEPTH``, or than
    the interpreter can parse, is a 400, not a 500. A lone surrogate is removed: it is half of a character (a script
    that cuts an emoji in two sends one), no database column can store it, and nothing can show it. Removing it rather
    than refusing the body keeps a form with half an emoji in it from failing as a whole, and every check after this
    one runs on exactly the text that is stored."""

    def parse(self, stream, media_type=None, parser_context=None):
        try:
            data = super().parse(stream, media_type, parser_context)
        except RecursionError:
            raise ParseError({"detail": "The JSON is nested too deeply.", "code": "bad_body"})
        if nested_too_deeply(data):
            raise ParseError({"detail": "The JSON is nested too deeply.", "code": "bad_body"})
        if not isinstance(data, dict):
            raise ParseError({"detail": "Send the fields as a JSON object.", "code": "bad_body"})
        return without_lone_surrogates(data)
