from types import SimpleNamespace

from django.test import SimpleTestCase

from assistant import smalltalk
from assistant.scope import ALL, DISTRICT, Scope


def district_scope():
    return Scope(mode=DISTRICT, state=SimpleNamespace(name='Maharashtra'), district=SimpleNamespace(name='Pune'))


class SmallTalkKindTests(SimpleTestCase):
    def test_small_talk_is_recognised(self):
        cases = {
            smalltalk.GREETING: ['hello', 'Hello!', 'hi', 'Hii', 'hey there', 'Good morning', 'namaste', 'नमस्ते',
                                 'नमस्कार', 'hi hello', 'Hello Ask IndianDistricts', 'hi 👋'],
            smalltalk.THANKS: ['thanks', 'Thank you!', 'ok thanks', 'thank you so much', 'thx', 'धन्यवाद'],
            smalltalk.ACK: ['ok', 'Okay.', 'great', 'got it', 'hmm', 'ठीक आहे'],
            smalltalk.BYE: ['bye', 'Goodbye!', 'ok bye'],
            smalltalk.ABOUT: ['who are you?', 'What can you do', 'help', 'how can you help me?'],
        }
        for expected, messages in cases.items():
            for message in messages:
                with self.subTest(message=message):
                    self.assertEqual(smalltalk.kind(message), expected)

    def test_real_questions_are_not_small_talk(self):
        questions = [
            'hi, which crops grow in Pune?',
            'hello what are the festivals of Gadchiroli',
            'thanks, and what about Nashik?',
            'help me find irrigation data',
            'ok compare it with Pune',
            'good roads in Pune',
            'What is Hurda?',
            'who are you voting for',
            'How has irrigated area changed over the years?',
            '',
            '???',
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertIsNone(smalltalk.kind(question))


class SmallTalkReplyTests(SimpleTestCase):
    def test_greeting_on_a_district_page_names_the_district(self):
        text, followups = smalltalk.reply('hello', district_scope())
        self.assertIn('Pune', text)
        self.assertEqual(len(followups), 3)
        self.assertTrue(all('Pune' in question for question in followups))

    def test_greeting_in_all_mode_is_general(self):
        text, followups = smalltalk.reply('hi', Scope(mode=ALL))
        self.assertIn('any district', text)
        self.assertEqual(len(followups), 3)

    def test_thanks_has_no_follow_up_chips(self):
        text, followups = smalltalk.reply('thanks', district_scope())
        self.assertIn('welcome', text)
        self.assertEqual(followups, [])

    def test_a_real_question_gets_no_small_talk_reply(self):
        self.assertIsNone(smalltalk.reply('hi, which crops grow in Pune?', district_scope()))
