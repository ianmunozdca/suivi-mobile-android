import unittest
from datetime import date

from conversation_drive.parsing import ParseError, parse_backup, group_messages, phone


class ParsingTests(unittest.TestCase):
    def test_sms_xml_keeps_both_directions_and_decodes_entities(self):
        raw = b'<smses><sms address="+33600000001" date="1787669339312" type="1" body="Merci,&#10;Oui &amp; non"/><sms address="+33600000001" date="1787669406000" type="2" body="Reponse"/></smses>'
        backup = parse_backup(raw)
        self.assertEqual(backup.kind, 'sms')
        self.assertEqual([m.direction for m in backup.messages], ['recu', 'envoye'])
        self.assertEqual(backup.messages[0].text, 'Merci,\nOui & non')
        self.assertEqual(backup.messages[0].at.hour, 16)
        self.assertEqual(backup.messages[0].at.date(), date(2026, 8, 25))

    def test_xml_fragments_and_inclusive_local_date(self):
        # 19 May 22:00 UTC == 20 May 00:00 Paris.
        import datetime
        stamp = int(datetime.datetime(2026, 5, 19, 22, tzinfo=datetime.timezone.utc).timestamp()*1000)
        raw = f'<sms address="0600000001" date="{stamp-1}" type="1" body="avant"/> <sms address="+33600000001" date="{stamp}" type="2" body="apres"/>'.encode()
        result = group_messages(parse_backup(raw), date(2026, 5, 20))
        self.assertEqual([m.text for m in result['+33600000001']], ['apres'])

    def test_full_xml_declaration_and_comment(self):
        raw = b'<?xml version="1.0" encoding="UTF-8"?><!-- export --><smses count="1"><sms address="+33600000001" date="1787669406000" type="2" body="Bonjour"/></smses>'
        self.assertEqual(len(parse_backup(raw).messages), 1)

    def test_xml_unsafe_or_incomplete_is_rejected(self):
        for raw in [b'<!DOCTYPE s [<!ENTITY x SYSTEM "file:///secret">]><smses/>',
                    b'<smses><sms address="+33600000001"',
                    b'<smses><mms/></smses>',
                    b'<smses><sms address="+33600000001" date="NaN" type="1" body="x"/></smses>',
                    b'<smses><sms address="+33600000001" date="1787669406000" type="3" body="x"/></smses>']:
            with self.subTest(raw=raw), self.assertRaises(ParseError):
                parse_backup(raw)

    def test_sms_numbers_split_without_losing_outgoing(self):
        raw = b'<sms address="+33600000001" date="1787669406000" type="2" body="A"/><sms address="+33600000002" date="1787669406000" type="1" body="B"/>'
        groups = group_messages(parse_backup(raw), date(2026, 5, 20))
        self.assertEqual(set(groups), {'+33600000001', '+33600000002'})
        self.assertEqual(groups['+33600000001'][0].text, 'A')

    def test_whatsapp_android_multiline_and_system_message(self):
        raw = ('19/05/2026, 23:59 - Les messages sont chiffres.\n'
               '20/05/2026, 00:00 - Moi: Bonjour\nSuite\n'
               '21/05/2026, 11:10 - Client: Merci').encode()
        backup = parse_backup(raw)
        self.assertEqual(backup.kind, 'whatsapp')
        groups = group_messages(backup, date(2026, 5, 20), '+33600000001')
        self.assertEqual([m.text for m in groups['+33600000001']], ['Bonjour\nSuite', 'Merci'])

    def test_whatsapp_ios_bom_and_directional_marks(self):
        raw = '\ufeff[20/05/26 14:02:03] \u200eClient: Salut'.encode('utf-8')
        self.assertEqual(parse_backup(raw).messages[0].sender, 'Client')

    def test_whatsapp_requires_conversation_assignment(self):
        backup = parse_backup(b'20/05/2026, 12:00 - Moi: Bonjour')
        with self.assertRaises(ParseError):
            group_messages(backup, date(2026, 5, 20))

    def test_invalid_date_is_not_continuation(self):
        with self.assertRaises(ParseError):
            parse_backup(b'20/05/2026, 12:00 - Moi: A\n32/05/2026, 12:00 - Moi: B')

    def test_unrecognized_or_binary_input_rejected(self):
        for data in [b'', b'garbage', b'\x00\x01\xff']:
            with self.subTest(data=data), self.assertRaises(ParseError):
                parse_backup(data)

    def test_phone_normalization_is_explicit(self):
        self.assertEqual(phone('06 00 00 00 01'), '+33600000001')
        self.assertEqual(phone('0032 470 00 00 00'), '+32470000000')
        self.assertEqual(phone('12345'), '12345')
        with self.assertRaises(ParseError):
            phone('Client')


if __name__ == '__main__':
    unittest.main()
