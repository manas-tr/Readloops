"""Manage the local adult pilot. Actual consent is always entered interactively."""
import argparse
from datetime import datetime, timezone
import json
import os
from pilot_store import CONSENT, enroll, folder, get_participant, participant_path, registry, withdraw, save_feedback
from pilot_analysis import export_review, build_report, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    entry = commands.add_parser('enroll', help='Read consent with an adult participant, then allocate a code.')
    entry.add_argument('--language', choices=['en', 'el'], required=True)
    entry.add_argument('--contact', required=True, help='Actual organiser contact or an agreed in-person withdrawal route.')
    serve = commands.add_parser('serve', help='Run the backend for one enrolled participant only.')
    serve.add_argument('code')
    review = commands.add_parser('review', help='Export local recordings and a blank, blinded human-review form.')
    review.add_argument('code')
    feedback = commands.add_parser('feedback', help='Optional participant usability questions; Enter skips.')
    feedback.add_argument('code')
    commands.add_parser('report', help='Generate a local aggregate report; missing values stay null.')
    remove = commands.add_parser('withdraw', help='Close the participant backend first. Revoke and erase their local files.')
    remove.add_argument('code')
    remove.add_argument('--confirm', action='store_true')
    purge = commands.add_parser('purge-expired', help='List expired participants; --confirm deletes their local files.')
    purge.add_argument('--confirm', action='store_true')
    args = parser.parse_args()
    if args.command == 'enroll':
        print(CONSENT[args.language])
        print('\nOrganiser / Διοργανωτής:', args.contact)
        adult = input('\nAre you 18 or older? / Είστε τουλάχιστον 18 ετών; Type YES or ΝΑΙ: ').strip().upper() in ('YES', 'ΝΑΙ')
        agreed = input('Do you understand and freely agree? / Κατανοείτε και συμφωνείτε ελεύθερα; Type AGREE or ΣΥΜΦΩΝΩ: ').strip().upper() in ('AGREE', 'ΣΥΜΦΩΝΩ')
        person = enroll(args.language, args.contact, adult, agreed)
        print('\nKeep this participant code / Κρατήστε αυτόν τον κωδικό:', person['id'])
        print('Delete personal data by:', person['delete_by'])
        print('Start the participant backend:')
        print(f'.\\.venv\\Scripts\\python.exe backend\\pilot.py serve {person["id"]}')
    elif args.command == 'serve':
        person = get_participant(args.code)
        os.environ['READLOOPS_PILOT_ID'] = person['id']
        os.environ['READLOOPS_DB'] = str(participant_path(person['id']))
        from pilot_runtime import participant
        participant()  # Reject configuration drift before accepting requests.
        import uvicorn
        uvicorn.run('main:app', host='127.0.0.1', port=8000)
    elif args.command == 'review':
        print(export_review(args.code))
    elif args.command == 'feedback':
        get_participant(args.code)
        print('Optional questions. Press Enter to skip any question. / Προαιρετικές ερωτήσεις. Πατήστε Enter για παράλειψη.')
        ease = input('Ease of use: 1 very difficult to 5 very easy / Ευκολία χρήσης: 1 πολύ δύσκολη έως 5 πολύ εύκολη: ').strip()
        reuse = input('Would you use it again? YES/NO / Θα το χρησιμοποιούσατε ξανά; ΝΑΙ/ΟΧΙ: ').strip().upper()
        if reuse not in ('', 'YES', 'NO', 'ΝΑΙ', 'ΟΧΙ'):
            raise ValueError('Enter YES, NO, ΝΑΙ, ΟΧΙ, or leave blank.')
        issue = input('Problems: recording, transcription, navigation, saving, exercises. Comma-separated, NONE for no problems, Enter to skip. / Προβλήματα: ηχογράφηση, μεταγραφή, πλοήγηση, αποθήκευση, ασκήσεις. Χρησιμοποιήστε τους αγγλικούς κωδικούς: ').strip().lower()
        problems = None if not issue else [] if issue == 'none' else [item.strip() for item in issue.split(',')]
        print(json.dumps(save_feedback(args.code, int(ease) if ease else None, None if not reuse else reuse in ('YES', 'ΝΑΙ'), problems), ensure_ascii=False))
    elif args.command == 'report':
        report = build_report()
        path = folder() / 'aggregate-report.json'
        write_json(path, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print('\nLocal report:', path)
    elif args.command == 'withdraw':
        if not args.confirm:
            parser.error('Close the participant backend, then repeat with --confirm to delete their local data.')
        print(json.dumps(withdraw(args.code), ensure_ascii=False, indent=2))
        write_json(folder() / 'aggregate-report.json', build_report())
    else:
        with registry() as db:
            expired = [row['id'] for row in db.execute("SELECT id, delete_by FROM participants WHERE status='active'") if datetime.now(timezone.utc) >= datetime.fromisoformat(row['delete_by'])]
        for code in expired:
            print(json.dumps(withdraw(code)) if args.confirm else code)
        if args.confirm:
            write_json(folder() / 'aggregate-report.json', build_report())
        print(f'{len(expired)} expired records. Close participant servers before deleting with --confirm.')


if __name__ == '__main__':
    try:
        from pilot_compat import dispatch
        dispatch()
        main()
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
