"""Formatted mails: Claude writes Markdown, the script makes the HTML version.

What matters is what the HTML can do once opened in a mail client: no raw HTML from the text, no link other than
web and mail addresses, no image fetched from the web; and that the text version stays as written.
"""
import re
import unittest

from helpers import scenarios

ADMIN = scenarios.ADMIN


class Rendering(unittest.TestCase):
    def setUp(self):
        self.b = scenarios.Bench()
        self.addCleanup(self.b.close)
        self.a = self.b.a

    def html(self, text, images=None):
        return self.a.to_html(text, 'r2\nAssistant', images)

    def test_bold_italic_lists_and_tables(self):
        page, _ = self.html('**Le 16 h 23** est *le moins cher*.\n\n- un\n- deux\n\n| Train | Prix |\n|---|--:|\n'
                            '| 9776 | 74 € |\n')
        self.assertIn('<strong>Le 16 h 23</strong>', page)
        self.assertIn('<em>le moins cher</em>', page)
        self.assertEqual(len(re.findall(r'<li>', page)), 2)
        self.assertRegex(page, r'<table style="border-collapse')
        self.assertRegex(page, r'<td style="[^"]*text-align:right">74 €</td>')

    def test_raw_html_is_shown_as_text(self):
        page, _ = self.html('<script>alert(1)</script> <img src="https://x.example/p.gif"> <a href="https://x">a</a>')
        self.assertNotIn('<script', page)
        self.assertNotIn('<img src="https://x.example', page)
        self.assertIn('&lt;script&gt;', page)

    def test_only_web_and_mail_links(self):
        page, _ = self.html('[a](javascript:alert(1)) [b](/page) [c](file:///etc/passwd) [d](https://ok.example/x) '
                            '[e](mailto:a@example.org) [f](data:text/html,x)')
        hrefs = re.findall(r'href="([^"]*)"', page)
        self.assertEqual(hrefs, ['https://ok.example/x', 'mailto:a@example.org'])
        for kept in ('a', 'b', 'c', 'f'):
            self.assertIn(kept, re.sub(r'<[^>]+>', ' ', page))

    def test_bare_addresses_become_links_but_not_in_code(self):
        page, _ = self.html('Aperçu : https://preview.example/page?x=1&k=abc.\n\n```\nhttps://in.code.example\n```')
        self.assertIn('href="https://preview.example/page?x=1&amp;k=abc"', page)
        self.assertNotIn('href="https://in.code.example', page)

    def test_images_only_from_attached_files(self):
        page, used = self.html('![carte](carte.png) ![suivi](https://tracker.example/p.png)', {'carte.png': 'c1@r2'})
        self.assertIn('src="cid:c1@r2"', page)
        self.assertNotIn('tracker.example', re.findall(r'<img[^>]*>', page)[-1])
        self.assertEqual(len(re.findall(r'<img', page)), 1)
        self.assertEqual(used, {'carte.png'})

    def test_signature_is_text(self):
        page, _ = self.a.to_html('x', '<b>r2</b>\nline')
        self.assertIn('&lt;b&gt;r2&lt;/b&gt;<br>line', page)

    def test_script_lists_and_diffs_are_not_reinterpreted(self):
        name = self.a.md_code('site/content/*a*_b_.md')
        diff = self.a.md_block('- old line\n+ new line\n# not a heading\n```', 'diff')
        page, _ = self.html(f'Files:\n  - {name} (+1 −1)\n\n{diff}')
        self.assertIn('<code style', page)
        self.assertIn('site/content/*a*_b_.md', page)
        self.assertNotIn('<em>', page)
        pre = re.search(r'<pre.*?</pre>', page, re.S).group()
        self.assertIn('+ new line', pre)
        self.assertNotIn('<h1', page)


class Sending(unittest.TestCase):
    def setUp(self):
        self.b = scenarios.Bench()
        self.addCleanup(self.b.close)
        self.a = self.b.a

    def test_a_reply_carries_text_and_html_and_inline_images(self):
        st = self.a.new_thread(ADMIN, 'Sujet')
        st['last_in'] = {'mid': '<x@example.org>', 'refs': []}
        img, pdf = f'{self.b.tmp}/carte.png', f'{self.b.tmp}/detail.pdf'
        open(img, 'wb').write(b'\x89PNG\r\n\x1a\nfake')
        open(pdf, 'wb').write(b'%PDF-1.4 fake')
        self.a.reply(st, '**Voici** la carte :\n\n![carte](carte.png)', attachments=[img, pdf])
        m = self.b.out(ADMIN)[-1]
        self.assertEqual(m.get_body(('plain',)).get_content().split('\n')[0], '**Voici** la carte :')
        page = m.get_body(('html',)).get_content()
        self.assertIn('<strong>Voici</strong>', page)
        cid = re.search(r'src="cid:([^"]+)"', page).group(1)
        related = [p for p in m.walk() if p['Content-ID'] == f'<{cid}>']
        self.assertEqual(len(related), 1)
        self.assertEqual([p.get_filename() for p in m.iter_attachments()], ['detail.pdf'])

    def test_alerts_to_the_admin_stay_plain_text(self):
        self.a.alert_admin('test', 'Trace:\n  *x* _y_ # z')
        m = self.b.out(ADMIN)[-1]
        self.assertEqual(m.get_content_type(), 'text/plain')
        self.assertIn('*x* _y_ # z', m.get_content())


if __name__ == '__main__':
    unittest.main()
