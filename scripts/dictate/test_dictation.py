import unittest

from dictate.dictation import RATE, StableText, boundary, decode, remove_loops


class LiveDictation(unittest.TestCase):
    def test_loops_and_real_double(self):
        words = 'heel heel goed. OpenCo. OpenCo. OpenCo. OpenCo. Ga verder'.split()
        self.assertEqual(' '.join(remove_loops(words)), 'heel heel goed. OpenCo. OpenCo. Ga verder')
        text = StableText()
        self.assertEqual(text.update('Dit is een test. Dit is een test. Klaar.', True), 'Dit is een test. Klaar.')

    def test_long_window_does_not_replay_last_words(self):
        voice = b'\x00\x10' * (6 * RATE)
        self.assertGreaterEqual(boundary(voice, False, 11 * RATE), 11 * RATE)

    def test_partial_revision_and_release(self):
        text = StableText()
        self.assertEqual(text.update('Dit is een tes', False), '')
        self.assertEqual(text.update('Dit is een test.', False), 'Dit is een')
        self.assertEqual(text.update('Dit is een test met tekst', False), 'test')
        self.assertEqual(text.update('Dit is een test met tekst.', True), 'met tekst.')

    def test_pause_and_continuous_speech(self):
        voice = b'\x00\x10' * RATE
        self.assertEqual(boundary(voice, False), 0)
        self.assertGreater(boundary(voice + bytes(RATE), False), len(voice))
        self.assertLess(boundary(voice * 6, False), 12 * RATE)

    def test_silence_cannot_echo_the_prompt(self):
        self.assertEqual(decode(None, bytes(RATE)), '')
