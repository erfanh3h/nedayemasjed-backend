"""Tests for poll events: admin management, guest/user voting, and non-registrability."""

from tests.test_api import _admin_headers


def _user_headers(client, mobile="09123334455", full_name="حسین محمدی"):
    otp_req = client.post("/api/auth/otp/request", json={"mobile": mobile})
    assert otp_req.status_code == 200, otp_req.text
    code = otp_req.json()["sandbox_code"]
    otp_verify = client.post(
        "/api/auth/otp/verify",
        json={"mobile": mobile, "code": code, "full_name": full_name},
    )
    assert otp_verify.status_code == 200, otp_verify.text
    return {"Authorization": f"Bearer {otp_verify.json()['access_token']}"}


def test_poll_event_lifecycle_guest_and_user_voting(client):
    admin_headers = _admin_headers(client)

    # 1. Poll with fewer than 2 options must be rejected
    bad_res = client.post(
        "/api/admin/events",
        headers=admin_headers,
        json={
            "title": "نظرسنجی ناقص",
            "event_type": "poll",
            "start_at": "1405/05/01",
            "poll_options": [{"text": "فقط یک گزینه"}],
        },
    )
    assert bad_res.status_code == 422

    # 2. Create a valid public single-choice poll
    create_res = client.post(
        "/api/admin/events",
        headers=admin_headers,
        json={
            "title": "نظرسنجی ساعت برگزاری مراسم",
            "summary": "لطفاً ساعت مناسب را انتخاب کنید",
            "event_type": "poll",
            "category": "ceremony",
            "start_at": "1405/05/01",
            "requires_auth": False,
            "poll_question": "بهترین زمان برگزاری مراسم چه ساعتی است؟",
            "poll_allow_multiple": False,
            "poll_show_results": True,
            "poll_options": [
                {"text": "ساعت ۱۹:۰۰"},
                {"text": "ساعت ۲۰:۳۰"},
                {"text": "ساعت ۲۱:۳۰"},
            ],
            "status": "published",
        },
    )
    assert create_res.status_code == 201, create_res.text
    poll = create_res.json()
    assert poll["event_type"] == "poll"
    assert len(poll["poll_options"]) == 3
    opt1_id = poll["poll_options"][0]["id"]
    opt2_id = poll["poll_options"][1]["id"]
    slug = poll["slug"]

    # 3. Poll cannot be registered for
    reg_res = client.post(
        f"/api/public/events/{slug}/register",
        json={"guest_name": "علی رضایی", "guest_mobile": "09121112233"},
    )
    assert reg_res.status_code == 400

    # 4. Single-choice poll rejects multiple options
    multi_err = client.post(
        f"/api/public/events/{slug}/vote",
        json={"option_ids": [opt1_id, opt2_id], "voter_token": "guest-tok-1"},
    )
    assert multi_err.status_code == 400

    # 5. Guest votes successfully
    guest_vote = client.post(
        f"/api/public/events/{slug}/vote",
        json={"option_ids": [opt1_id], "voter_token": "guest-tok-1"},
    )
    assert guest_vote.status_code == 200, guest_vote.text
    voted_data = guest_vote.json()
    assert voted_data["poll_total_votes"] == 1
    assert voted_data["user_voted_option_ids"] == [opt1_id]

    # 6. Duplicate guest vote with same token is rejected
    dup_guest = client.post(
        f"/api/public/events/{slug}/vote",
        json={"option_ids": [opt2_id], "voter_token": "guest-tok-1"},
    )
    assert dup_guest.status_code == 409

    # 7. Public GET with voter_token reflects guest's previous vote
    get_guest = client.get(f"/api/public/events/{slug}?voter_token=guest-tok-1")
    assert get_guest.status_code == 200
    assert get_guest.json()["user_voted_option_ids"] == [opt1_id]

    # 8. Logged-in user votes successfully
    user_headers = _user_headers(client, mobile="09123334455", full_name="حسین محمدی")
    user_vote = client.post(
        f"/api/public/events/{slug}/vote",
        headers=user_headers,
        json={"option_ids": [opt2_id]},
    )
    assert user_vote.status_code == 200, user_vote.text
    assert user_vote.json()["poll_total_votes"] == 2
    assert user_vote.json()["user_voted_option_ids"] == [opt2_id]

    # 9. Duplicate user vote is rejected
    dup_user = client.post(
        f"/api/public/events/{slug}/vote",
        headers=user_headers,
        json={"option_ids": [opt1_id]},
    )
    assert dup_user.status_code == 409

    # 10. Admin poll-votes & CSV export
    admin_votes = client.get(f"/api/admin/events/{poll['id']}/poll-votes", headers=admin_headers)
    assert admin_votes.status_code == 200
    assert len(admin_votes.json()["items"]) == 2
    assert admin_votes.json()["event"]["poll_total_votes"] == 2

    csv_res = client.get(f"/api/admin/events/{poll['id']}/poll-votes.csv", headers=admin_headers)
    assert csv_res.status_code == 200
    assert "ساعت ۱۹:۰۰" in csv_res.text
    assert "حسین محمدی" in csv_res.text


def test_poll_requires_auth_and_multiple_choice(client):
    admin_headers = _admin_headers(client)

    create_res = client.post(
        "/api/admin/events",
        headers=admin_headers,
        json={
            "title": "نظرسنجی ویژه اعضا",
            "event_type": "poll",
            "start_at": "1405/05/10",
            "requires_auth": True,
            "poll_allow_multiple": True,
            "poll_options": [
                {"text": "گزینه اول"},
                {"text": "گزینه دوم"},
                {"text": "گزینه سوم"},
            ],
            "status": "published",
        },
    )
    assert create_res.status_code == 201
    poll = create_res.json()
    opt1, opt2 = poll["poll_options"][0]["id"], poll["poll_options"][1]["id"]

    # Guest blocked when requires_auth=True
    guest_res = client.post(
        f"/api/public/events/{poll['slug']}/vote",
        json={"option_ids": [opt1], "voter_token": "guest-xyz"},
    )
    assert guest_res.status_code == 401

    # Logged-in user can select multiple options
    user_headers = _user_headers(client, mobile="09127778899", full_name="زهرا کریمی")
    user_res = client.post(
        f"/api/public/events/{poll['slug']}/vote",
        headers=user_headers,
        json={"option_ids": [opt1, opt2]},
    )
    assert user_res.status_code == 200
    assert user_res.json()["user_voted_option_ids"] == [opt1, opt2]
    assert user_res.json()["poll_total_votes"] == 1


def test_poll_only_requires_question_and_options(client):
    admin_headers = _admin_headers(client)

    # Regular registration event still requires title and start_at
    bad_evt = client.post(
        "/api/admin/events",
        headers=admin_headers,
        json={"event_type": "registration", "title": "رویداد بدون تاریخ"},
    )
    assert bad_evt.status_code == 422

    # Poll with only question and 2 options succeeds without title, start_at, or location
    minimal_poll = client.post(
        "/api/admin/events",
        headers=admin_headers,
        json={
            "event_type": "poll",
            "poll_question": "آیا برنامه هفتگی ادامه یابد؟",
            "poll_options": [{"text": "بله"}, {"text": "خیر"}],
        },
    )
    assert minimal_poll.status_code == 201, minimal_poll.text
    data = minimal_poll.json()
    assert data["title"] == "آیا برنامه هفتگی ادامه یابد؟"
    assert data["poll_question"] == "آیا برنامه هفتگی ادامه یابد؟"
    assert data["start_at"] == ""
    assert len(data["poll_options"]) == 2

