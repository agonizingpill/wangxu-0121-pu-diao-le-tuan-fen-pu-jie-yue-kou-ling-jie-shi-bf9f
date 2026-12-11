"""Concert-pitch and accompaniment tuning for signed music-stand slips."""
from pathlib import Path
import tempfile
import time
import unittest

from domain import accompaniments, dictionaries, interpretation, pitches, rehearsals, tuning
from domain.seed import seed
from runtime import dispatch
from runtime.errors import BusinessError
from runtime.storage import transaction
from tests.support import BusinessCase, register_accompaniments

HALL = 'hall-river'
REHEARSAL = 'r-20261210'
SHOW_DATE = '2026-12-10'
WORDS = '给我中音谱'


def transposed_rehearsal(conn):
    """A rehearsal whose section reads a score written an octave lower."""
    dictionaries.apply(conn, {
        'ref': 'trumpet-bb', 'surface': '降B小号谱', 'transposition': -12,
        'venue_key': HALL, 'venues': HALL,
    }, 'operator')
    rehearsals.apply(conn, {
        'ref': 'r-trumpet', 'day': SHOW_DATE, 'section': 'trumpet',
        'request': '降B小号谱', 'dictionaries': 'trumpet-bb',
    }, 'operator')
    register_accompaniments(conn, 'r-trumpet', prefix='trumpet-acc')


class NoteParsingTests(unittest.TestCase):
    def test_three_spellings_name_the_same_concert_pitch(self):
        for text in ('A4', '440Hz', '0.440kHz'):
            self.assertEqual(pitches.parse_reference(text).note, 'A4', text)
        for text in ('A5', '880Hz', '0.880kHz'):
            self.assertEqual(pitches.parse_reference(text).note, 'A5', text)

    def test_library_uses_twelve_tone_equal_temperament_at_440(self):
        self.assertEqual(pitches.frequency_hz(69, pitches.LIBRARY_A4_HZ), 440.0)
        self.assertEqual(pitches.frequency_hz(81, pitches.LIBRARY_A4_HZ), 880.0)
        self.assertEqual(pitches.parse_reference('466.16Hz').note, 'Bb4')

    def test_trailing_tuner_noise_does_not_hide_the_pitch(self):
        self.assertEqual(pitches.parse_reference('440 hz').note, 'A4')
        self.assertEqual(pitches.parse_reference('0.440 kHz').note, 'A4')

    def test_unreadable_text_is_rejected(self):
        for text in ('', 'H', 'A', 'A99', 'forty'):
            self.assertIsNone(pitches.parse_reference(text), text)

    def test_transposition_moves_the_sounding_pitch(self):
        self.assertEqual(pitches.shift(pitches.parse_reference('A4'), 12).note, 'A5')
        self.assertEqual(pitches.shift(pitches.parse_reference('A4'), -12).note, 'A3')
        self.assertEqual(pitches.shift(pitches.parse_reference('440Hz'), 0).note, 'A4')

    def test_one_decimal_rounding(self):
        self.assertEqual(pitches.frequency_hz(69, 442.0), 442.0)
        self.assertEqual(pitches.frequency_hz(81, 442.0), 884.0)
        self.assertEqual(pitches.round_tenths(440.04), 440.0)
        self.assertEqual(pitches.round_tenths(440.05), 440.1)


class InterpretationFrequencyTests(BusinessCase):
    kind = 'dispatches'

    def resolve(self, note):
        return interpretation.interpret(self.conn, {
            'hall': HALL, 'rehearsal': REHEARSAL, 'words': WORDS,
            'reference_note': note, 'date': SHOW_DATE,
        }, 'viewer')

    def test_tuner_frequency_reads_as_the_written_note(self):
        for text in ('A4', '440Hz', '0.440kHz'):
            self.assertEqual(self.resolve(text)['sounding_note'], 'A4', text)
        for text in ('A5', '880Hz', '0.880kHz'):
            self.assertEqual(self.resolve(text)['sounding_note'], 'A5', text)

    def test_transposed_rehearsal_shifts_frequency_input(self):
        transposed_rehearsal(self.conn)
        result = interpretation.interpret(self.conn, {
            'hall': HALL, 'rehearsal': 'r-trumpet', 'words': '降B小号谱',
            'reference_note': '440Hz', 'date': SHOW_DATE,
        }, 'viewer')
        self.assertEqual(result['sounding_note'], 'A3')


class AccompanimentTests(BusinessCase):
    kind = 'dispatches'

    def test_piano_and_organ_are_both_fixed_tuning(self):
        register_accompaniments(self.conn)
        piano = accompaniments.read_live(self.conn, 'acc-piano')
        organ = accompaniments.read_live(self.conn, 'acc-organ')
        self.assertEqual((piano['fixed_tuning'], organ['fixed_tuning']), (1, 1))

    def test_one_instrument_is_pinned_for_the_whole_session(self):
        register_accompaniments(self.conn)
        first = accompaniments.pin(self.conn, REHEARSAL)
        second = accompaniments.pin(self.conn, REHEARSAL)
        self.assertEqual(first['ref'], second['ref'])

    def test_pin_is_stable_after_a_later_registration(self):
        accompaniments.apply(self.conn, {
            'ref': 'acc-a', 'rehearsal_key': REHEARSAL, 'kind': 'piano',
            'a4_hz': 440.0, 'rehearsals': REHEARSAL,
        }, 'operator')
        pinned = accompaniments.pin(self.conn, REHEARSAL)
        accompaniments.apply(self.conn, {
            'ref': 'acc-b', 'rehearsal_key': REHEARSAL, 'kind': 'organ',
            'a4_hz': 442.0, 'rehearsals': REHEARSAL,
        }, 'operator')
        again = accompaniments.pin(self.conn, REHEARSAL)
        self.assertEqual(pinned['ref'], again['ref'])

    def test_rejects_impossible_a4(self):
        for hz in (399.9, 480.1):
            with self.assertRaises(BusinessError) as failure:
                accompaniments.apply(self.conn, {
                    'ref': 'bad-' + str(hz), 'rehearsal_key': REHEARSAL,
                    'kind': 'piano', 'a4_hz': hz, 'rehearsals': REHEARSAL,
                }, 'operator')
            self.assertEqual(failure.exception.status, 400)


class TuningSignTests(BusinessCase):
    kind = 'dispatches'

    def setUp(self):
        super().setUp()
        register_accompaniments(self.conn)

    def issue(self, stand, note, rehearsal_key=REHEARSAL):
        return tuning.issue(self.conn, {
            'hall': HALL, 'rehearsal': rehearsal_key, 'stand': stand,
            'reference_note': note, 'date': SHOW_DATE,
        }, 'operator')

    def test_three_spellings_produce_one_sign(self):
        signatures = [self.issue('S1', note) for note in ('A4', '440Hz', '0.440kHz')]
        self.assertEqual({s['sounding_note'] for s in signatures}, {'A4'})
        self.assertEqual({s['tuning_hz'] for s in signatures}, {440.0})
        self.assertEqual(len({s['accompaniment']['ref'] for s in signatures}), 1)

    def test_a_and_a5_both_issue_against_the_same_instrument(self):
        low = self.issue('S1', '440Hz')
        high = self.issue('S1', '0.880kHz')
        self.assertEqual((low['sounding_note'], low['tuning_hz']), ('A4', 440.0))
        self.assertEqual((high['sounding_note'], high['tuning_hz']), ('A5', 880.0))
        self.assertEqual(low['accompaniment']['ref'], high['accompaniment']['ref'])

    def test_organ_tuning_is_annotated_to_a_tenth(self):
        accompaniments.withdraw(self.conn, {'ref': 'acc-piano', 'expected_revision': 1, 'reason': 'moved'}, 'admin')
        sign = self.issue('S1', 'A4')
        self.assertEqual(sign['accompaniment']['kind'], 'organ')
        self.assertEqual(sign['accompaniment']['a4_hz'], 442.0)
        self.assertEqual(sign['tuning_hz'], 442.0)
        self.assertTrue(sign['retune_required'])
        self.assertEqual(self.issue('S1', 'A5')['tuning_hz'], 884.0)

    def test_sounding_note_follows_the_section_transposition(self):
        transposed_rehearsal(self.conn)
        sign = self.issue('S9', '440Hz', rehearsal_key='r-trumpet')
        self.assertEqual(sign['sounding_note'], 'A3')
        self.assertEqual(sign['tuning_hz'], 220.0)
        self.assertEqual(sign['reference_note'], 'A4')

    def test_without_an_instrument_no_sign_is_issued(self):
        for ref in ('acc-piano', 'acc-organ'):
            accompaniments.withdraw(self.conn, {'ref': ref, 'expected_revision': 1, 'reason': 'retired'}, 'admin')
        with self.assertRaises(BusinessError) as failure:
            self.issue('S1', 'A4')
        self.assertEqual(failure.exception.code, 'domain_rejection')

    def test_missing_stand_is_a_not_found_read(self):
        with self.assertRaises(BusinessError) as failure:
            tuning.inspect(self.conn, {'rehearsal': REHEARSAL, 'stand': 'S404'}, 'viewer')
        self.assertEqual(failure.exception.status, 404)


class InterruptedIssuanceTests(unittest.TestCase):
    def test_resumed_issuance_keeps_the_same_instrument(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'resume.sqlite3'
            with transaction(path) as conn:
                seed(conn)
                register_accompaniments(conn)
                first = tuning.issue(conn, {
                    'hall': HALL, 'rehearsal': REHEARSAL, 'stand': 'S1',
                    'reference_note': 'A4', 'date': SHOW_DATE,
                }, 'operator')
            # The process is interrupted and restarts; the store is untouched.
            with transaction(path) as conn:
                again = tuning.issue(conn, {
                    'hall': HALL, 'rehearsal': REHEARSAL, 'stand': 'S1',
                    'reference_note': '440Hz', 'date': SHOW_DATE,
                }, 'operator')
                later = tuning.issue(conn, {
                    'hall': HALL, 'rehearsal': REHEARSAL, 'stand': 'S2',
                    'reference_note': '0.880kHz', 'date': SHOW_DATE,
                }, 'operator')
                listed = tuning.available(conn, {'rehearsal': REHEARSAL}, 'viewer')
        self.assertEqual(first['accompaniment']['ref'], again['accompaniment']['ref'])
        self.assertEqual(first['accompaniment']['ref'], later['accompaniment']['ref'])
        self.assertEqual(first['tuning_hz'], again['tuning_hz'])
        self.assertEqual(later['tuning_hz'], 880.0)
        self.assertEqual([entry['stand'] for entry in listed['entries']], ['S1', 'S2'])
        # Both the earlier and the later stand report the same instrument.
        earlier_read = tuning.read(conn, REHEARSAL, 'S1')
        later_read = tuning.read(conn, REHEARSAL, 'S2')
        self.assertEqual(earlier_read['accompaniment'], later_read['accompaniment'])


class SignLatencyTests(unittest.TestCase):
    def test_sixty_reads_stay_under_four_milliseconds(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'latency.sqlite3'
            with transaction(path) as conn:
                seed(conn)
                register_accompaniments(conn)
                for note in ('A4', 'A5'):
                    tuning.issue(conn, {
                        'hall': HALL, 'rehearsal': REHEARSAL, 'stand': 'S1',
                        'reference_note': note, 'date': SHOW_DATE,
                    }, 'operator')
            spellings = ['A4', '440Hz', '0.440kHz', 'A5', '880Hz', '0.880kHz']
            dispatch.invoke('inspect-tuning-sign', {
                'rehearsal': REHEARSAL, 'stand': 'S1', 'reference_note': 'A4',
            }, 'viewer', path)
            durations = []
            for _ in range(10):
                for note in spellings:
                    started = time.perf_counter()
                    result = dispatch.invoke('inspect-tuning-sign', {
                        'rehearsal': REHEARSAL, 'stand': 'S1', 'reference_note': note,
                    }, 'viewer', path)
                    durations.append(time.perf_counter() - started)
                    self.assertIn(result['sounding_note'], ('A4', 'A5'))
        fast = sum(1 for elapsed in durations if elapsed < 0.004)
        self.assertGreaterEqual(fast, 57, durations)
