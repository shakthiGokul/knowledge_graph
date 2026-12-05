from pprint import pprint
from typing import Any

from psycopg import Connection
from psycopg.rows import DictRow, dict_row

from meeting_kg.config import get_Settings

MEETING_COLUMNS = """
    SELECT m.meeting_id, m.title, m.project, m.started_at,
           m.duration_min, m.organiser_email
    FROM meetings AS m
"""

MEETING_QUERY_ALL = MEETING_COLUMNS + """
    ORDER BY m.started_at
"""

MEETING_QUERY_BY_ID = MEETING_COLUMNS + """
    WHERE m.meeting_id = ANY(%s)
    ORDER BY m.started_at
"""

# Start from attendees so an attendee missing from `people` is still kept
# (their full_name and team come back as None).
ATTENDANCE_QUERY = """
    SELECT a.meeting_id, a.email, p.full_name, p.company AS team
    FROM attendees AS a
    LEFT JOIN people AS p ON p.email = a.email
    WHERE a.meeting_id = ANY(%s)
    ORDER BY a.meeting_id, a.email
"""

UTTERANCES_QUERY = """
    SELECT u.meeting_id, u.utterance_id, u.seq, u.speaker_label,
           u.speaker_email, u.text
    FROM utterances AS u
    WHERE u.meeting_id = ANY(%s)
    ORDER BY u.meeting_id, u.seq
"""


def get_meetings(meeting_ids: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Return meetings keyed by meeting_id, each with its attendees and utterances.

    Pass None to load every meeting.
    """
    settings = get_Settings()
    with Connection[DictRow].connect(
        settings.NEON_DATABASE_URL.get_secret_value(),
        row_factory=dict_row,
    ) as connection:
        if meeting_ids is None:
            meeting_rows = connection.execute(MEETING_QUERY_ALL).fetchall()
        else:
            meeting_rows = connection.execute(
                MEETING_QUERY_BY_ID, (meeting_ids,)
            ).fetchall()

        meetings = {
            row["meeting_id"]: {**row, "attendees": [], "utterances": []}
            for row in meeting_rows
        }
        if not meetings:
            return {}

        ids = list(meetings)
        for row in connection.execute(ATTENDANCE_QUERY, (ids,)):
            meetings[row.pop("meeting_id")]["attendees"].append(row)

        for row in connection.execute(UTTERANCES_QUERY, (ids,)):
            meetings[row.pop("meeting_id")]["utterances"].append(row)

    return meetings


if __name__ == "__main__":
    pprint(get_meetings(["M-001"]), sort_dicts=False, width=120)
