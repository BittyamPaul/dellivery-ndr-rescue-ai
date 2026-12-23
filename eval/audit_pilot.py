"""Read private pilot ZIP and print aggregate-only profile; no raw values or IDs."""
import argparse
import json
import re
import zipfile
from collections import Counter

REASONS = {'CUSTOMER_NOT_REACHABLE', 'ADDRESS_ISSUE', 'CUSTOMER_REFUSED', 'FUTURE_DELIVERY_REQUESTED', 'COD_NOT_READY'}
LANGS = {'en', 'hi', 'hinglish', 'ta'}
ACTIONS = {'reattempt', 'address_update', 'prepaid', 'rto', 'no_reply', 'close_politely', 'redirect', 'no_promise', 'opt_out'}
SLOTS = {'morning', 'afternoon', 'evening'}

def bucket(v, allowed):
    return v if v in allowed else 'missing' if v is None else 'other'

def counts(vals):
    return dict(sorted(Counter(vals).items()))

def pin_ok(v):
    return isinstance(v, str) and bool(re.fullmatch(r'[1-9][0-9]{5}', v))

def audit(path):
    with zipfile.ZipFile(path) as z:
        def read(name):
            return [json.loads(line) for line in z.read(name).splitlines() if line.strip()]
        events = read('ndr_events.jsonl')
        chats = read('sample_conversations.jsonl')
    addresses = [r['gold'] for r in chats if r['gold']['action'] == 'address_update']
    reschedules = [r['gold'] for r in chats if r['gold']['action'] == 'reattempt']
    # Never print unexpected categorical values, which could contain private text.
    return {
        'ndr': {
            'records': len(events),
            'unique_ndr_ids': len({r['ndr_id'] for r in events}),
            'unique_awbs': len({r['awb'] for r in events}),
            'unique_customer_phones_count_only': len({r['customer']['phone'] for r in events}),
            'distinct_brands': len({r['brand'] for r in events}),
            'distinct_cities': len({r['address']['city'] for r in events}),
            'reason_counts': counts(bucket(r['reason_code'], REASONS) for r in events),
            'preferred_language_counts': counts(bucket(r['customer']['preferred_language'], LANGS) for r in events),
            'attempt_counts': counts(str(r['attempt_no']) if r['attempt_no'] in (1,2) else 'other' for r in events),
            'payment_counts': counts(bucket(r['payment_mode'], {'COD','prepaid','PREPAID'}) for r in events),
            'not_ordered_remarks': sum(r['reason_code']=='CUSTOMER_REFUSED' and r['courier_remark']=='Customer says not ordered' for r in events),
            'address_remark_counts': {
                'pincode_mismatch': sum(r['reason_code']=='ADDRESS_ISSUE' and r['courier_remark']=='Pincode mismatch' for r in events),
                'missing_house_number': sum(r['reason_code']=='ADDRESS_ISSUE' and r['courier_remark']=='Address incomplete, house number missing' for r in events),
                'landmark_needed': sum(r['reason_code']=='ADDRESS_ISSUE' and r['courier_remark']=='Could not locate, landmark needed' for r in events),
            },
            'invalid_stored_pincode_shape': sum(not pin_ok(r['address']['pincode']) for r in events),
            'cod_amount_min_inr': min(r['cod_amount'] for r in events),
            'cod_amount_max_inr': max(r['cod_amount'] for r in events),
        },
        'conversations': {
            'records': len(chats),
            'unique_ids': len({r['conversation_id'] for r in chats}),
            'distinct_brands': len({r['brand'] for r in chats}),
            'gold_labeled': sum(bool(r.get('gold',{}).get('action')) for r in chats),
            'language_counts': counts(bucket(r['language'], LANGS) for r in chats),
            'reason_counts': counts(bucket(r['reason_code'], REASONS) for r in chats),
            'action_counts': counts(bucket(r['gold']['action'], ACTIONS) for r in chats),
            'turn_count_distribution': counts(str(len(r['customer_turns'])) for r in chats),
            'distinct_exact_templates': len({(r['reason_code'],r['language'],tuple(r['customer_turns'])) for r in chats}),
            'recovery_oriented_gold_count': sum(r['gold']['action'] in {'reattempt','address_update','prepaid'} for r in chats),
            'address_cases_requiring_pincode_rejection': sum(bool(r.get('must_reject_pincode')) for r in addresses),
            'address_gold_invalid_final_pincode_shape': sum(not pin_ok(r['pincode']) for r in addresses),
            'reattempt_day_offsets': counts(str(r['day_offset']) if r['day_offset'] in (0,1,2,3) else 'other' for r in reschedules),
            'reattempt_slots': counts(bucket(r['slot'], SLOTS) for r in reschedules),
            'reason_action_counts': counts(bucket(r['reason_code'],REASONS)+' / '+bucket(r['gold']['action'],ACTIONS) for r in chats),
            'language_action_counts': counts(bucket(r['language'],LANGS)+' / '+bucket(r['gold']['action'],ACTIONS) for r in chats),
        }
    }

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pilot_zip')
    args = parser.parse_args()
    print(json.dumps(audit(args.pilot_zip), indent=2, ensure_ascii=False))
