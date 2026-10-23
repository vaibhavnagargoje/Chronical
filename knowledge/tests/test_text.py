from django.test import SimpleTestCase

from knowledge.embedding.sparse import document_vector, query_vector, tokenize
from knowledge.text.chunker import MAX_TOKENS, estimate_tokens, split_text
from knowledge.text.html import html_to_text


class HtmlToTextTests(SimpleTestCase):
    def test_google_docs_spans_join_into_one_paragraph(self):
        html = (
            '<p class="c0"><span class="c5">The name Latur is believed to have originated during the '
            'period of </span><span class="c4">Rashtrakuta</span><span class="c5">&nbsp;rule.</span></p>\n'
            '<p class="c0"><span class="c5">Second paragraph.</span></p>'
        )
        self.assertEqual(
            html_to_text(html),
            'The name Latur is believed to have originated during the period of Rashtrakuta rule.\n\n'
            'Second paragraph.',
        )

    def test_lists_become_bullets(self):
        html = '<ul><li><p><span>Jowar</span></p></li><li><span>Bajra</span></li></ul>'
        self.assertEqual(html_to_text(html), '- Jowar\n- Bajra')

    def test_table_becomes_markdown(self):
        html = (
            '<table><tbody>'
            '<tr><td><p><span>Masculine</span></p></td><td><p><span>Meaning</span></p></td></tr>\n'
            '<tr><td><p><span>ghodā</span></p></td><td><p><span>horse</span></p></td></tr>'
            '</tbody></table>'
        )
        self.assertEqual(
            html_to_text(html),
            '| Masculine | Meaning |\n| --- | --- |\n| ghodā | horse |',
        )

    def test_empty_and_script(self):
        self.assertEqual(html_to_text(''), '')
        self.assertEqual(html_to_text('<script>x()</script><p> </p>'), '')


class ChunkerTests(SimpleTestCase):
    def test_short_text_is_one_chunk(self):
        self.assertEqual(split_text('A short section.'), ['A short section.'])

    def test_unsplit_section_stays_whole(self):
        text = 'word ' * 2000
        self.assertEqual(len(split_text(text, split=False)), 1)

    def test_long_text_splits_with_overlap(self):
        sentences = [f'Sentence number {i} talks about irrigation in the district.' for i in range(200)]
        text = '\n\n'.join(' '.join(sentences[i:i + 5]) for i in range(0, 200, 5))
        chunks = split_text(text)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(estimate_tokens(chunk), MAX_TOKENS + 80)
        # The next chunk repeats the end of the previous one
        last_sentence = chunks[0].split('. ')[-1].strip()
        self.assertIn(last_sentence.rstrip('.'), chunks[1])

    def test_long_table_repeats_header(self):
        rows = '\n'.join(f'| Taluka {i} | {i * 100} | {i * 7} |' for i in range(300))
        table = '| Taluka | Area | Wells |\n| --- | --- | --- |\n' + rows
        chunks = split_text(table)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertTrue(chunk.startswith('| Taluka | Area | Wells |\n| --- | --- | --- |'))


class SparseVectorTests(SimpleTestCase):
    def test_deterministic_and_folds_diacritics(self):
        self.assertEqual(document_vector('ghodā horse'), document_vector('ghoda horse'))
        self.assertEqual(query_vector('Irrigated Area'), query_vector('irrigated area'))

    def test_stopwords_dropped_and_devanagari_kept_whole(self):
        self.assertEqual(tokenize('The area of the district'), ['area', 'district'])
        self.assertEqual(tokenize('महाराष्ट्र राज्य'), ['महाराष्ट्र', 'राज्य'])

    def test_query_weights_are_one(self):
        indices, values = query_vector('drip irrigation drip')
        self.assertEqual(len(indices), 2)
        self.assertEqual(values, [1.0, 1.0])
