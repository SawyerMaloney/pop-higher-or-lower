"""Service package: re-exports the public API of every submodule.

The service layer owns transactions; DAO functions flush only (see
AGENTS.md). `from app import services` keeps working for existing
callers; new code may import from the specific submodule.
"""

from app.services.core import (EASTERN, ResolvedPair, resolve_pair)

from app.services.game import (GuessResult, _recently_departed_ids, difficulty_band_width, _draw_replacement, list_sets, missed_country_ids, start_game, start_game_with_session, make_guess, RECENTLY_DEPARTED_COOLDOWN, DIFFICULTY_MIN_RATIO, DIFFICULTY_DECAY, DIFFICULTY_MIN_CANDIDATES, DIFFICULTY_MAX_WIDENINGS)

from app.services.scores import (record_game_over, get_leaderboard, leaderboard_window_start, get_leaderboard_window, LEADERBOARD_WINDOWS, MAX_LEADERBOARD_LIMIT)

from app.services.africa import (AfricaCountryData, AfricaGameStateData, AfricaLastGuessData, AfricaStepData, list_africa_countries, get_africa_country_by_rank, get_africa_country_by_name, get_next_country, is_correct_next_guess, start_africa_game, get_africa_game_state, submit_africa_guess, reveal_next_africa_hint, reveal_africa_answer, MAX_HINT_LEVEL)

from app.services.telemetry import (record_client_event, get_event_log, list_event_types, CLIENT_EVENT_TYPES)

from app.services.admin import (_validate_pagination, PlayerSummary, PlayerDetail, search_players, get_player_detail, update_player, delete_player, search_scores, get_score_detail, update_score, delete_score, MAX_PAGE_LIMIT)

from app.services.metrics import (internal_counts, _event_visitor, _window_stats, _bucket_counts, get_dashboard_metrics)
