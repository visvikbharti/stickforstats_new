"""The handler that the question route called, for the tests that held the route to what it computed.

POST /api/v1/autonomous/query/ reads no question in this version and answers every request with status 501: the
part of the server that reads a question was never loaded, and the route ran the first test that the profile of
the table suggested, whatever had been asked (tests/test_the_question_route_stops.py). The handler below the route
is still in the code. What it computes on a table is held there, through this function, which hands it the rows as
the route did and returns what the route put into its answer from the handler's result.
"""
import json

import pandas as pd
from rest_framework.renderers import JSONRenderer

from core.services.autonomous_query_handler import AutonomousQueryHandler
from core.services.plain_language_translator import OutputMode

URL = "/api/v1/autonomous/query/"


def the_handlers_answer(rows, query="What do the data say?", mode=OutputMode.PLAIN_ENGLISH, alpha=0.05):
    result = AutonomousQueryHandler().handle_query(query, pd.DataFrame(rows), mode=mode, alpha=alpha)
    answer = {
        "query": result.query,
        "parsed_intent": result.parsed_intent,
        "profile_summary": result.profile_summary,
        "cascade_result": result.cascade_result,
        "translation": result.translation,
        "inferred_questions": result.inferred_questions,
        "suggested_next_steps": result.suggested_next_steps,
        "confidence": result.confidence,
        "warnings": result.warnings,
    }
    # as the route's answer was written: through the framework's JSON
    return json.loads(JSONRenderer().render(answer))
