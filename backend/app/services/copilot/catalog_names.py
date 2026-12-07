"""Match catalog labels across differences in case, spacing and punctuation."""
import re
import unicodedata


def lookup_key(value: str) -> str:
    # Keep meaningful characters such as the + in Security+ or the # in C#.
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"[^\w+#]+", " ", value.replace("_", " ")).strip()
