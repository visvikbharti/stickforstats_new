"""
Expert Mode no longer exists.

A request to version 1.2.0 could hold `"expert_mode": true`, and a test then ran in spite of a critical
finding. No finding stops a test any more, so there is nothing to override. A request that still names
the mode is not refused: it is answered as any other, and the answer says in one line, under the name
that was sent, that the mode is gone. This is the one place that reads the name.
"""

from rest_framework.request import Empty

FIELD = "expert_mode"
SAYS = "Expert Mode no longer exists: no finding of an assumption check stops a test. This request was answered as any other."


class RetiredModeMiddleware:
    """Adds the line to the answer of an API request whose body names the mode."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_template_response(self, request, response):
        """Called before an answer of the API is rendered. Only a body that the view has read is
        looked at: an answer that was given without it (a limit, a missing login) does not read it
        here either."""
        asked = (getattr(response, "renderer_context", None) or {}).get("request")
        body = getattr(asked, "_full_data", Empty)
        if body is not Empty and hasattr(body, "keys") and FIELD in body and isinstance(response.data, dict):
            response.data = {**response.data, FIELD: SAYS}
        return response
