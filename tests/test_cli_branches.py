"""Additional CLI branch coverage for validation and error handling."""

from unittest.mock import patch

from click.testing import CliRunner

import swoop
from swoop import Passengers, PriceResult, SearchLeg, SearchResult, TransportConfig
from swoop.cli import main
from swoop.cli import commands


class TestSearchCommandBranches:
    @patch("swoop.search", return_value=SearchResult())
    def test_every_option_reaches_search(self, search):
        CliRunner().invoke(main, [
            "search", "JFK", "LAX", "2030-06-15", "-r", "2030-06-22", "-c", "business", "-s", "duration",
            "-p", "2", "--children", "1", "--infants-in-seat", "1", "--infants-on-lap", "1",
            "--carry-on", "2", "--checked-bags", "3",
            "--nonstop", "--max-stops", "2", "-a", "DL", "-a", "AF", "--flight", "DL10", "--include-basic",
            "--depart-after", "8", "--depart-before", "12", "--arrive-after", "10", "--arrive-before", "16",
            "--return-depart-after", "9", "--return-depart-before", "18",
            "--max-duration", "600", "--min-layover", "45", "--max-layover", "180",
            "--max-results", "5", "--beam-width", "6", "--time-budget", "7",
            "--timeout", "45", "--retries", "4", "--country", "GB", "--currency", "EUR", "--proxy", "http://p",
        ], catch_exceptions=False)
        search.assert_called_once_with(
            "JFK", "LAX", "2030-06-15", return_date="2030-06-22", cabin="business", sort=swoop.SORT_DURATION,
            passengers=Passengers(
                adults=2, children=1, infants_in_seat=1, infants_on_lap=1, carry_on_bags=2, checked_bags=3
            ),
            max_stops=0, airlines=["DL", "AF"], flight_number="DL10", include_basic_economy=True,
            earliest_departure=8, latest_departure=12, earliest_arrival=10, latest_arrival=16,
            return_earliest_departure=9, return_latest_departure=18,
            max_duration=600, min_layover=45, max_layover=180,
            max_results=5, beam_width=6, time_budget=7,
            transport=TransportConfig(timeout=45, retries=4, country="GB", currency="EUR", proxy="http://p"),
        )

    @patch("swoop.search_legs", return_value=SearchResult())
    def test_filters_apply_to_every_leg(self, search_legs):
        CliRunner().invoke(main, [
            "search", "--leg", "JFK", "LAX", "2030-06-15", "--leg", "LAX", "SFO", "2030-06-18",
            "-s", "cheapest", "-p", "3", "--checked-bags", "1", "--max-stops", "1", "-a", "DL",
            "--max-duration", "600", "--min-layover", "45", "--max-layover", "180",
        ], catch_exceptions=False)
        filters = dict(max_stops=1, airlines=["DL"], max_duration=600, min_layover=45, max_layover=180)
        search_legs.assert_called_once_with(
            [
                SearchLeg(from_airport="JFK", to_airport="LAX", date="2030-06-15", **filters),
                SearchLeg(from_airport="LAX", to_airport="SFO", date="2030-06-18", **filters),
            ],
            cabin="economy", passengers=Passengers(adults=3, checked_bags=1), sort=swoop.SORT_CHEAPEST,
            include_basic_economy=False, transport=TransportConfig(),
            max_results=None, beam_width=None, time_budget=None,
        )

    def test_build_price_selector_command_shell_quotes_input(self):
        selector = "sel'ector with space"
        command = commands._build_price_selector_command(selector)
        assert command == "swoop price --selector 'sel'\"'\"'ector with space'"

    def test_rejects_positional_and_leg_together(self):
        runner = CliRunner()
        result = runner.invoke(
            main,
            [
                "search",
                "JFK",
                "LAX",
                "2026-06-15",
                "--leg",
                "JFK",
                "LAX",
                "2026-06-15",
            ],
        )
        assert result.exit_code == 2
        assert "positional args and --leg cannot be used together" in result.stderr

    def test_requires_positional_triplet_or_leg_mode(self):
        runner = CliRunner()
        result = runner.invoke(main, ["search"])
        assert result.exit_code == 2
        assert "provide ORIGIN DESTINATION DATE or use --leg" in result.stderr

    def test_rejects_leg_with_return(self):
        runner = CliRunner()
        result = runner.invoke(
            main,
            [
                "search",
                "--leg",
                "JFK",
                "LAX",
                "2026-06-15",
                "--return",
                "2026-06-22",
            ],
        )
        assert result.exit_code == 2
        assert "--leg cannot be combined with --return" in result.stderr

    def test_rejects_leg_with_flight_filter(self):
        runner = CliRunner()
        result = runner.invoke(
            main,
            [
                "search",
                "--leg",
                "JFK",
                "LAX",
                "2026-06-15",
                "--flight",
                "DL2300",
            ],
        )
        assert result.exit_code == 2
        assert "--leg cannot be combined with --flight" in result.stderr

    def test_rejects_leg_with_time_windows(self):
        runner = CliRunner()
        result = runner.invoke(
            main,
            [
                "search",
                "--leg",
                "JFK",
                "LAX",
                "2026-06-15",
                "--depart-after",
                "8",
            ],
        )
        assert result.exit_code == 2
        assert "time-window filters are not supported with --leg searches" in result.stderr

    def test_requires_complete_positional_triplet(self):
        runner = CliRunner()
        result = runner.invoke(main, ["search", "JFK", "LAX"])
        assert result.exit_code == 2
        assert "ORIGIN DESTINATION DATE are all required" in result.stderr


class TestPriceCommandBranches:
    def test_selector_is_mutually_exclusive_with_shorthand(self):
        runner = CliRunner()
        result = runner.invoke(
            main,
            [
                "price",
                "JFK",
                "LAX",
                "--depart",
                "2026-06-15",
                "DL2300",
                "--selector",
                "selector-1",
            ],
        )
        assert result.exit_code == 2
        assert "mutually exclusive" in result.stderr

    def test_selector_rejects_pricing_overrides(self):
        runner = CliRunner()
        result = runner.invoke(
            main,
            [
                "price",
                "--selector",
                "selector-1",
                "--cabin",
                "business",
            ],
        )
        assert result.exit_code == 2
        assert "self-contained and cannot be combined with pricing" in result.stderr.replace("\n", " ")

    def test_leg_pricing_rejects_max_stops(self):
        runner = CliRunner()
        result = runner.invoke(
            main,
            [
                "price",
                "--leg",
                "JFK",
                "LAX",
                "2026-06-15",
                "DL2300",
                "--max-stops",
                "1",
            ],
        )
        assert result.exit_code == 2
        assert "--max-stops is not supported with explicit --leg pricing" in result.stderr

    def test_price_requires_selector_shorthand_or_leg(self):
        runner = CliRunner()
        result = runner.invoke(main, ["price"])
        assert result.exit_code == 2
        assert "provide ORIGIN DEST with --depart, or use --leg/--selector" in result.stderr

    @patch("swoop.price_selector")
    def test_selector_not_found_message_is_specific(self, mock_price_selector):
        mock_price_selector.return_value = None
        runner = CliRunner()
        result = runner.invoke(main, ["price", "--selector", "selector-1", "-q"])
        assert result.exit_code == 1
        assert "Selected itinerary no longer exists" in result.stderr

    @patch("swoop.price_selector")
    def test_selector_mode_renders_table_for_found_result(self, mock_price_selector):
        mock_price_selector.return_value = PriceResult(price=342, currency="USD", fare_brand="Main Cabin", rpc_calls=1)
        runner = CliRunner()
        result = runner.invoke(main, ["price", "--selector", "selector-1", "-q"])
        assert result.exit_code == 0
        assert "$342" in result.output
