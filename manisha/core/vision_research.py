"""Safe, user-directed external research links for Vision AI."""
from urllib.parse import quote_plus


MAX_RESEARCH_QUERY_LENGTH = 500


def normalize_research_query(query):
    if not isinstance(query, str):
        raise ValueError("Research topic must be text.")
    if any(ord(char) < 32 for char in query):
        raise ValueError("Research topic contains unsupported control characters.")
    normalized = " ".join(query.split())
    if not normalized:
        raise ValueError("Enter an object or topic to research.")
    if len(normalized) > MAX_RESEARCH_QUERY_LENGTH:
        raise ValueError("Research topic must be 500 characters or fewer.")
    return normalized


def build_research_urls(query):
    """Build fixed-provider search URLs; never fetch or execute page content."""
    topic = quote_plus(normalize_research_query(query))
    return {
        "web": "https://www.google.com/search?q=" + topic,
        "images": "https://www.google.com/search?tbm=isch&q=" + topic,
        "videos": "https://www.youtube.com/results?search_query=" + topic,
        "news": "https://www.google.com/search?tbm=nws&q=" + topic,
    }
