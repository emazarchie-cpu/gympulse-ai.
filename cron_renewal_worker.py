import os
import sys
import logging
from datetime import datetime, timezone
# Connect to your existing Supabase structure
import gympulse_billing as gbill
import gympulse_memberpay as gmp
import gympulse_whatsapp as gwa
import gympulse_workspaces as gw

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

def automate_daily_expiry_payouts():
    """
    Scans every active gym member across Nigeria and automatically triggers 
    WhatsApp renewals on the exact day their plan expires.
    """
    sc = gbill._service()
    if not sc:
        logging.error("Database connection failure. Could not run worker job.")
        return

    today_iso = gw.today_local().isoformat()
    logging.info(f"🚀 Running Daily Renewal Loop for Date: {today_iso}")

    try:
        # 1. Pull all active members whose plan ends exactly today
        query = sc.table("members").select(
            "id, gym_id, full_name, phone, email, membership_end, archived"
        ).eq("membership_end", today_iso).eq("archived", False)
        
        expiring_members = query.execute().data or []
        logging.info(f"Found {len(expiring_members)} members expiring today.")

        for member in expiring_members:
            member_id = member["id"]
            gym_id = member["gym_id"]

            # 2. Fetch the corresponding Gym context data
            gym_rows = sc.table("gyms").select("business_name").eq("id", gym_id).limit(1).execute().data
            if not gym_rows:
                continue
            biz_name = gym_rows[0].get("business_name", "your gym")

            # 3. Pull their explicit active membership activity plan specifications
            act_rows = sc.table("member_activity").select("membership_type, monthly_fee").eq("member_id", member_id).limit(1).execute().data
            if not act_rows:
                continue
            activity = act_rows[0]

            # 4. Assemble the internal parameters payload
            member_payload = {
                "id": member_id,
                "full_name": member["full_name"],
                "phone": member["phone"],
                "email": member["email"],
                "end": gw.today_local()
            }
            
            # Map activity plan data matching your schema structures
            plan_name = gw.plan_name(activity.get("membership_type"))
            
            # 5. Execute the automated send directly to Meta's Cloud API
            logging.info(f"Sending automated checkout blast to: {member['full_name']} ({member['phone']})")
            
            ok, info = gwa.send_member(
                supabase=sc,
                gym_id=gym_id,
                m=member_payload,
                kind="renewal",
                ref=f"auto-cron:{today_iso}",
                subject="Subscription Renewal Pass",
                body="",  # Populated dynamically by template build layout
                buttons=[]
            )
            
            if ok:
                logging.info(f"✅ Auto-sent successfully. Message Reference Token: {info}")
            else:
                logging.error(f"❌ Failed to deliver to {member['full_name']}: {info}")

    except Exception as e:
        logging.error(f"Critical execution error during daily cron loop: {str(e)}")

if __name__ == "__main__":
    automate_daily_expiry_payouts()
