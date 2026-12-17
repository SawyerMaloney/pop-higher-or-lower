"""DAO package: re-exports every function from the per-table modules.

Flush-only policy: writes are flushed (so generated ids/timestamps are
populated) but never committed here. The caller owns the transaction and
commits once, e.g. a game-over handler doing get_or_create_player +
add_score_for_player atomically. `from app import dao` keeps working.
"""

from app.dao.countries import (count_countries, count_countries_by_continent, get_country, get_country_by_name, list_countries, add_country, get_random_countries)

from app.dao.africa import (list_africa_countries_by_area, get_africa_hint, list_africa_hints, upsert_africa_hint, add_africa_game, get_africa_game, update_africa_game_progress, add_africa_guess, list_africa_guesses)

from app.dao.daily_attempts import (add_daily_attempt, get_daily_attempt, get_ranked_daily_attempt, list_attempts_for_visitor, list_attempts_for_date, update_daily_progress, set_daily_player_name, list_daily_perfects, list_daily_finished_ranked)

from app.dao.events import (add_event, _event_filters, list_events, count_events, list_events_for_session, list_guess_events_for_visitor, list_events_since, list_event_types)

from app.dao.players import (get_player, get_player_by_name, list_players, search_players, count_players, update_player, delete_player, add_player, get_or_create_player)

from app.dao.scores import (get_score, add_score_for_player, add_score, list_scores, list_scores_for_player, _score_filters, search_scores, count_scores, update_score, delete_score, top_scores)
