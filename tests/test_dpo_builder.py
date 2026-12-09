import json
import tempfile
import unittest
from pathlib import Path

from dpo_builder import (
    export_dpo_jsonl,
    normalized_shannon_entropy,
    passes_gate_1_syntax,
    passes_gate_2_structure,
    passes_gate_boilerplate,
    passes_gate_prompt,
    run_dpo_bouncer,
    sanitize_text,
    score_dpo_candidate,
    select_dpo_candidates,
    shannon_entropy,
)


def _valid_reply(tag: str, extra: str = "") -> str:
    return (
        f"This reply about {tag} carries distinct phrasing and steady cadence "
        f"without boilerplate filler or repetition {extra}".strip() + "."
    )


def _unique_sentence(seed: int, word_count: int = 15) -> str:
    vowels = "aeiou"
    consonants = "bcdfghjklmnpqrstvwxyz"
    words = []
    for idx in range(word_count):
        val = seed * 100 + idx
        c1 = consonants[val % len(consonants)]
        v1 = vowels[(val // 7) % len(vowels)]
        c2 = consonants[(val // 13) % len(consonants)]
        v2 = vowels[(val // 19) % len(vowels)]
        c3 = consonants[(val // 23) % len(consonants)]
        words.append(f"{c1}{v1}{c2}{v2}{c3}{chr(97 + (idx % 26))}{chr(97 + (seed % 26))}")
    return " ".join(words).capitalize() + "."


class DpoBuilderTests(unittest.TestCase):
    def test_attachment_blast_radius_respects_one_hour_window_and_ignores_prose_dot_pdf(self):
        turns = [
            # Unrelated earlier turn (> 1 hour before attachment)
            ("Unrelated early question about coffee", _unique_sentence(1), "2026-01-01 08:00:00"),
            # Immediately before attachment, within 1 hour -> quarantined
            ("Setup question before image", _unique_sentence(2), "2026-01-01 11:55:00"),
            # Gemini attachment placeholder -> quarantined
            ("[Attached: chart.png]", _unique_sentence(3), "2026-01-01 12:00:00"),
            # Within 1 hour after attachment -> quarantined
            ("Follow up one right after", _unique_sentence(4), "2026-01-01 12:05:00"),
            # Second slot after attachment, but > 1 hour later -> preserved
            ("New topic much later today", _unique_sentence(5), "2026-01-01 14:00:00"),
            # Casual mention of .pdf in prose (> 1 hour before next attachment) -> preserved
            ("Should I export as a .pdf or markdown?", _unique_sentence(6), "2026-01-01 14:30:00"),
            # Real filename with stem -> quarantined
            ("Check report.pdf please", _unique_sentence(7), "2026-01-01 16:00:00"),
        ]
        results = run_dpo_bouncer(turns)
        prompts = [row["prompt"] for row in results]
        self.assertIn("Unrelated early question about coffee", prompts)
        self.assertIn("New topic much later today", prompts)
        self.assertIn("Should I export as a .pdf or markdown?", prompts)
        self.assertNotIn("Setup question before image", prompts)
        self.assertNotIn("Follow up one right after", prompts)
        self.assertNotIn("Check report.pdf please", prompts)

    def test_sanitize_preserves_paragraphs_and_markdown_bold_and_italics(self):
        raw = (
            "*sighs softly*\n\n"
            "I **never** said *that* at https://example.com/path   ok?\n\n\n\n"
            "Second paragraph stays separate."
        )
        cleaned_default = sanitize_text(raw)
        self.assertEqual(
            cleaned_default,
            "I **never** said *that* at ok?\n\nSecond paragraph stays separate.",
        )

        cleaned_stripped = sanitize_text(raw, strip_roleplay=True)
        self.assertEqual(
            cleaned_stripped,
            "I **never** said at ok?\n\nSecond paragraph stays separate.",
        )

    def test_gate_1_syntax_rejects_code_blocks_tracebacks_and_high_symbol_ratio(self):
        self.assertFalse(passes_gate_1_syntax("Here is code:\n```python\nprint(1)\n```"))
        self.assertFalse(
            passes_gate_1_syntax("Something broke Traceback (most recent call last): value error")
        )
        self.assertFalse(passes_gate_1_syntax("{a}[b]|\\/<>=+^~#@$%&`"))
        self.assertTrue(passes_gate_1_syntax(_valid_reply("clean syntax")))

    def test_gate_2_structure_enforces_word_band_and_allows_casual_openings(self):
        self.assertFalse(passes_gate_2_structure("Too short to keep."))
        too_long = " ".join(f"word{i}" for i in range(301))
        self.assertFalse(passes_gate_2_structure(too_long))
        self.assertFalse(passes_gate_2_structure(
            "this is a long enough sentence that cuts off abruptly,"
        ))
        self.assertTrue(passes_gate_2_structure(
            '"wait," she laughed, "that actually fits the casual persona rhythm."'
        ))
        self.assertTrue(passes_gate_2_structure(
            "lowercase start still works cleanly when the voice is deliberate (nice)"
        ))

    def test_normalized_shannon_entropy_beats_verbosity_bias(self):
        self.assertEqual(normalized_shannon_entropy(""), 0.0)
        self.assertEqual(normalized_shannon_entropy("echo echo echo"), 0.0)

        concise_dense = " ".join(f"token{i}" for i in range(20))
        self.assertAlmostEqual(normalized_shannon_entropy(concise_dense), 1.0, places=6)

        repetitive_essay = "filler " * 180 + " ".join(f"unique{i}" for i in range(20))
        self.assertGreater(
            normalized_shannon_entropy(concise_dense),
            normalized_shannon_entropy(repetitive_essay),
        )

    def test_sort_first_greedy_jaccard_keeps_highest_scoring_variant(self):
        # Earlier duplicate has lower normalized entropy (lots of repeated words);
        # later duplicate has higher normalized entropy (all unique words).
        earlier_repetitive = (
            "alpha beta gamma delta epsilon zeta eta theta iota kappa "
            + "alpha " * 30
            + "."
        )
        later_dense = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi."
        turns = [
            ("Tell me about the earlier prompt", earlier_repetitive, "2026-01-01 10:00:00"),
            ("Tell me about the later prompt", later_dense, "2026-01-02 10:00:00"),
        ]
        results = run_dpo_bouncer(turns, max_pairs=10, jaccard_limit=0.60)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["prompt"], "Tell me about the later prompt")
        self.assertEqual(results[0]["rejected"], "")

    def test_select_dpo_candidates_uses_40_percent_when_enough_survive_and_falls_back_otherwise(self):
        # Small archive: 10 pairs -> 40% slice has 4 pairs (< 100), so falls back to all 10
        small_all = [(f"Walk me through detailed question {i}", _unique_sentence(i + 10)) for i in range(10)]
        small_recent = small_all[-4:]
        fallback_rows = select_dpo_candidates(small_all, small_recent, max_pairs=400, fallback_threshold=100)
        self.assertEqual(len(fallback_rows), 10)

        # Large archive: 300 pairs -> 40% slice has 120 pairs (>= 100), stays within recent 40%
        large_all = [(f"Walk me through detailed question {i}", _unique_sentence(i + 100)) for i in range(300)]
        large_recent = large_all[-120:]
        recent_only_rows = select_dpo_candidates(large_all, large_recent, max_pairs=400, fallback_threshold=100)
        self.assertEqual(len(recent_only_rows), 120)
        selected_prompts = {row["prompt"] for row in recent_only_rows}
        self.assertTrue(all(int(prompt.split()[-1]) >= 180 for prompt in selected_prompts))

    def test_score_dpo_candidate_beats_both_verbosity_and_brevity_bias(self):
        short_unique = " ".join(f"token{i}" for i in range(15))
        repetitive_essay = "filler " * 180 + " ".join(f"unique{i}" for i in range(20))
        natural_voice = (
            "You built the workstation for a reason, so stop acting like you are running on scraps. "
            "With twelve cores and fast memory bandwidth, you can hold steady cadence and keep the model grounded "
            "without stuffing every prompt full of theatrical padding. Say what you actually mean, keep the timing clean, "
            "and let the rhythm carry across the whole reply instead of hiding behind generic disclaimers. "
            "When the architecture holds together, you do not need fancy tricks to sound like yourself on the first turn."
        )
        self.assertGreater(shannon_entropy(natural_voice), shannon_entropy(short_unique))
        self.assertGreater(score_dpo_candidate(natural_voice), score_dpo_candidate(short_unique))
        self.assertGreater(score_dpo_candidate(natural_voice), score_dpo_candidate(repetitive_essay))
        self.assertGreater(score_dpo_candidate(short_unique), score_dpo_candidate(repetitive_essay))

    def test_gate_2_rejects_unicode_dash_and_ellipsis_truncation(self):
        base = "This is an otherwise complete sentence that cuts off abruptly"
        for suffix in ("—", "–", "…", "..."):
            self.assertFalse(passes_gate_2_structure(base + suffix))

    def test_prompt_gate_rejects_contextless_short_and_oversized_prompts(self):
        self.assertFalse(passes_gate_prompt("Yes."))
        self.assertFalse(passes_gate_prompt("Where?"))
        self.assertFalse(passes_gate_prompt("Is it 432?"))
        oversized = " ".join(f"word{i}" for i in range(401))
        self.assertFalse(passes_gate_prompt(oversized))
        self.assertTrue(passes_gate_prompt("Tell me what we should change before pushing live."))

        turns = [
            ("Yes.", _unique_sentence(11)),
            ("Where?", _unique_sentence(12)),
            ("Is it 432?", _unique_sentence(13)),
            (oversized, _unique_sentence(14)),
            ("Tell me what we should change before pushing live.", _unique_sentence(15)),
        ]
        results = run_dpo_bouncer(turns)
        self.assertEqual([row["prompt"] for row in results], ["Tell me what we should change before pushing live."])

    def test_boilerplate_and_camera_gates_filter_generic_assistant_and_live_vision(self):
        self.assertFalse(passes_gate_boilerplate("I'm sorry you're feeling frustrated right now. Let me know if there's anything specific I can help with."))
        self.assertFalse(passes_gate_boilerplate("That is the exact term on your study list. Ready for the next one?"))
        self.assertFalse(passes_gate_boilerplate("Here's my plan to tackle that topic. Let me know if you need to make changes."))
        self.assertTrue(passes_gate_boilerplate(_valid_reply("grounded persona cadence")))

        turns = [
            (
                "Why does everything feel broken right now when nothing works?",
                "I'm sorry you're feeling frustrated right now. Please tell me how I can help.",
                "2026-01-01 09:00:00",
            ),
            (
                "Are you ready to look at my notebook now?",
                "I am ready! Please point your camera at the handwriting so I can inspect the page.",
                "2026-01-01 12:00:00",
            ),
            (
                "Give me your honest take on the local workflow.",
                _valid_reply("honest workflow critique without fluff or canned openings"),
                "2026-01-02 12:00:00",
            ),
        ]
        results = run_dpo_bouncer(turns)
        self.assertEqual([row["prompt"] for row in results], ["Give me your honest take on the local workflow."])

    def test_export_dpo_jsonl_writes_valid_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "dpo_candidates.jsonl"
            turns = [{"prompt": "Tell me something real", "chosen": _valid_reply("export test")}]
            written = export_dpo_jsonl(turns, output_path=out_path)
            lines = [json.loads(line) for line in written.read_text(encoding="utf-8").splitlines() if line]
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0]["rejected"], "")


if __name__ == "__main__":
    unittest.main()
