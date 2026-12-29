import argparse
import getpass
import sys
import auth
import database
import digest_settings 
import greetings 
import send_digest


def ask_password():
    first = getpass.getpass("Password (10+ characters): ")

    if first != getpass.getpass("Repeat the password: "):
        raise ValueError("The passwords did not match.")
    return first


def main(argv=None):
    parser = argparse.ArgumentParser(description="HR app administration")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("companies", help="list companies")

    p = sub.add_parser("create-company", help="new company and its first user")
    p.add_argument("--name", required=True)
    p.add_argument("--email", required=True)
    p.add_argument("--plan", default="basic", choices=list(auth.PLANS))

    p = sub.add_parser("add-user", help="add a user to an existing company")
    p.add_argument("--company", type=int, required=True)
    p.add_argument("--email", required=True)

    p = sub.add_parser("set-plan")
    p.add_argument("--company", type=int, required=True)
    p.add_argument("--plan", required=True, choices=list(auth.PLANS))

    p = sub.add_parser("requests", help="list change requests")
    p.add_argument("--status", choices=list(auth.STATUSES))

    p = sub.add_parser("set-size")
    p.add_argument("--id", type=int, required=True)
    p.add_argument("--size", required=True, choices=list(auth.SIZES))

    p = sub.add_parser("set-status")
    p.add_argument("--id", type=int, required=True)
    p.add_argument("--status", required=True, choices=list(auth.STATUSES))
    p = sub.add_parser("delete-company", help="permanently delete a company and all its data")
    p.add_argument("--company", type=int, required=True)
    p.add_argument("--include-default", action="store_true",
                   help="needed to delete company 1 (your own data)")
    p = sub.add_parser("reset-password", help="give a user a new temporary password")
    p.add_argument("--email", required=True)
    p = sub.add_parser("set-digest", help="set up a company's weekly email")
    p.add_argument("--company", type=int, required=True)
    p.add_argument("--recipients", required=True, help="comma-separated emails")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--tone", default="warm", choices=greetings.TONES)
    p.add_argument("--sign-off", default="")
    p.add_argument("--document-days", type=int, default=30)
    p.add_argument("--no-greetings", action="store_true")
    p.add_argument("--send-when-empty", action="store_true")

    p = sub.add_parser("digest-switch", help="turn a company's weekly email on or off")
    p.add_argument("--company", type=int, required=True)
    p.add_argument("--state", required=True, choices=["on", "off"])

    p = sub.add_parser("digest-status", help="show every company's weekly email setting")

    p = sub.add_parser("import-digest-config",
                       help="copy an old schedule_config.json into a company")
    p.add_argument("--company", type=int, required=True)
    p.add_argument("--file", default="schedule_config.json")    

    args = parser.parse_args(argv)
    database.init_db()

    try:
        if args.cmd == "companies":
            for c in auth.list_companies():
                print(f"{c['id']:>3}  {c['name']:<30} {c['plan']:<9} "
                      f"{c['employees']} employees, {c['users']} user(s)")

        elif args.cmd == "create-company":
            ids = auth.create_account(args.name, args.email, ask_password(), args.plan)
            print(f"Created company {ids['company_id']} with its first user.")

        elif args.cmd == "add-user":
            auth.create_user(args.company, args.email, ask_password())
            print("User added.")

        elif args.cmd == "set-plan":
            auth.set_plan(args.company, args.plan)
            print("Plan updated.")

        elif args.cmd == "requests":
            found = auth.list_all_requests(args.status)

            for r in found:
                flag = "PRIORITY " if r["priority"] else ""
                print(f"#{r['id']} [{r['status']}] {flag}{r['company_name']} ({r['plan']}) - "
                      f"{r['size']}, {r['billing']}, {r['discount_percent']}% off - "
                      f"{r['created_at']}\n   {r['subject']}\n   {r['details']}\n")

            if not found:
                print("No requests.")

        elif args.cmd == "set-size":
            auth.set_request_size(args.id, args.size)
            print("Size updated.")

        elif args.cmd == "set-status":
            auth.set_request_status(args.id, args.status)
            print("Status updated.")

        elif args.cmd == "delete-company":
            info = auth.company_summary(args.company)

            if info is None:
                raise ValueError("Company not found.")

            if args.company == database.DEFAULT_COMPANY and not args.include_default:
                raise ValueError("Company 1 holds your own data. Add --include-default "
                                 "if you really mean it.")

            print(f"Company {info['id']}: {info['name']} ({info['plan']})")
            print(f"This will permanently delete {info['employees']} employee(s), "
                  f"{info['users']} user(s) and {info['requests']} request(s).")

            if input("Type the company name exactly to confirm: ") != info["name"]:
                print("Name did not match. Nothing was deleted.")
                return 1

            print("Backup saved to", database.backup_database())
            auth.delete_company(args.company)
            print("Company deleted.")            

        elif args.cmd == "reset-password":
            temp = auth.generate_temp_password()
            auth.reset_password(args.email, temp)
            print("Temporary password:", temp)
            print("Send it only to the customer's registered email address.")

        elif args.cmd == "set-digest":
            digest_settings.save_settings(args.company, {
                "recipients": [r.strip() for r in args.recipients.split(",")],
                "days_ahead": args.days, "tone": args.tone, "sign_off": args.sign_off,
                "document_days": args.document_days,
                "include_greetings": not args.no_greetings,
                "send_when_empty": args.send_when_empty})
            print("Weekly email saved and turned on.")

        elif args.cmd == "digest-switch":
            digest_settings.set_enabled(args.company, args.state == "on")
            print(f"Weekly email turned {args.state}.")

        elif args.cmd == "digest-status":
            for c in auth.list_companies():
                s = digest_settings.get_settings(c["id"])

                if s is None:
                    state = "not set up"
                else:
                    state = ("ON" if s["enabled"] else "off") + " -> " + \
                            ", ".join(s["config"]["recipients"])

                print(f"{c['id']:>3}  {c['name']:<30} {state}")

        elif args.cmd == "import-digest-config":
            config, problems = send_digest.load_config(args.file)

            if problems:
                raise ValueError("; ".join(problems))

            digest_settings.save_settings(args.company, config)
            print("Settings copied and turned on.")
            
    except ValueError as error:
        print("Error:", error)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())