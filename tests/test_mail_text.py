"""What r2 reads of a mail: the person's own words, and the whole of the message they forward."""
import email.message
import unittest
from unittest import mock

from helpers import scenarios

HEADER = '---------- Forwarded message ---------\nDe : Someone <someone@example.org>\nSubject: Re: Text\n\n'
REPLY = 'It was for the other site. You can do both.\n\n-- \nSomeone\n\nOn Wed, Me <me@example.org> a\nécrit :\n\n'
QUOTED = '> The text is live:\n> https://www.example.org/text\n'


class MailText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        b = scenarios.Bench()
        cls.addClassCleanup(b.close)
        cls.a = b.a

    def read(self, text, subtype='plain'):
        m = email.message.EmailMessage()
        m.set_content(text, subtype=subtype)
        return self.a.mail_in.new_text(m)

    def test_a_forwarded_message_keeps_what_it_quotes(self):
        text = self.read('For you.\n\n-- \nMe\n\n' + HEADER + REPLY + QUOTED)
        self.assertTrue(text.startswith('For you.\n'))
        self.assertNotIn('\nMe\n', text.split('Forwarded')[0], 'the signature above it goes')
        self.assertIn('You can do both', text)
        self.assertIn('https://www.example.org/text', text)

    def test_the_same_in_a_mail_that_has_only_html(self):
        quote = '<blockquote>The text is live</blockquote>'
        self.assertIn('The text is live', self.read(
            '<div>For you.<br><div>---------- Forwarded message ---------<br>You can do both.</div>' + quote + '</div>',
            'html'))
        self.assertNotIn('The text is live', self.read('<p>Ok</p>' + quote, 'html'))

    def test_the_marker_of_an_iphone_is_found_whatever_its_entities(self):
        for marker in ('Début du message transféré&nbsp;:', 'D&eacute;but du message transf&#233;r&eacute;&#160;:'):
            quote = '<blockquote type="cite">'
            text = self.read(f'<div>Ok</div>{quote}{marker}<br></blockquote>{quote}The text is live</blockquote>',
                             'html')
            self.assertNotIn('The text is live', text, 'the marker is in a quote: an earlier forward')
            text = self.read(f'<div>For the site.</div><div>{marker}<br><br>{quote}A form</blockquote></div>'
                             f'{quote}1 &lt; 2 &amp;nbsp; is live</blockquote>', 'html')
            self.assertIn('A form', text)
            self.assertIn('1 < 2 &nbsp; is live', text, 'decoded once only')
            self.assertEqual(self.a.mail_in.own_text(text), 'For the site.')

    def test_an_entity_inside_a_tag_does_not_end_a_quote(self):
        for tag in ('<&#47;blockquote>', '<a x<&#47;blockquote="">'):
            text = self.read(f'<blockquote type="cite">{tag}Yes, publish</blockquote>', 'html')
            self.assertNotIn('Yes, publish', text)

    def test_a_reply_loses_the_mail_it_quotes_even_if_something_was_forwarded_in_it(self):
        quoted = ''.join(f'> {line}\n' for line in (HEADER + REPLY).splitlines())
        self.assertEqual(self.read('Ok\n\nOn Wed, r2 <r2@example.org> wrote:\n\n' + quoted), 'Ok')
        text = self.read('Ok\n\n-----Original Message-----\n' + HEADER + REPLY)
        self.assertEqual(self.a.mail_in.own_text(text), 'Ok')

    def test_what_is_forwarded_is_never_the_persons_own_word(self):
        text = self.read('For you.\n\n' + HEADER + 'ok, publish\n\n' + QUOTED)
        self.assertEqual(self.a.mail_in.own_text(text), 'For you.')
        text = self.read('<div>For you.<div>---------- Forwarded message ---------<br><blockquote>Yes, publish'
                         '</blockquote></div></div>', 'html')
        self.assertIn('Yes, publish', text)
        self.assertEqual(self.a.mail_in.own_text(text), 'For you.', 'even with nothing that ends the line')

    def test_no_preview_key_is_read_even_in_a_quote(self):
        with mock.patch.object(self.a.base, '_keys', ['a-private-key']):
            text = self.read(HEADER + '> https://preview.example.org/x?k=a-private-key\n')
        self.assertIn('preview.example.org/x?k=…', text)
        self.assertNotIn('a-private-key', text)


if __name__ == '__main__':
    unittest.main()
