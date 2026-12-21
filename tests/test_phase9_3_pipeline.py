from app.models.article import Article, ArticleStatus
from app.models.records import SchedulerConfig


def test_pipeline_control_defaults_off_and_admin_can_pause_resume(client, db_session_factory):
    with db_session_factory() as db:
        config = SchedulerConfig(id=1)
        db.add(config)
        db.commit()
        assert config.publisher_auto_queue_enabled is False
        assert config.automation_paused is False
    response = client.put("/api/v1/admin/pipeline/control", json={
        "publisher_auto_queue_enabled": True, "automation_paused": True,
    })
    assert response.status_code == 200
    assert response.json() == {"publisher_auto_queue_enabled": True, "automation_paused": True}
    assert client.get("/api/v1/admin/pipeline").json()["automation_paused"] is True
    assert client.put("/api/v1/admin/pipeline/control", json={"automation_paused": "yes"}).status_code == 422


def test_pipeline_status_reports_review_and_uncertain_without_requeue(client, db_session_factory):
    with db_session_factory() as db:
        db.add_all([
            Article(title="Review", status=ArticleStatus.REVIEW_PENDING, validation_status="NEEDS_REVIEW"),
            Article(title="Uncertain", status=ArticleStatus.APPROVED, publication_status="PUBLISH_UNCERTAIN"),
        ])
        db.commit()
    data = client.get("/api/v1/admin/pipeline").json()
    assert {row["stage"] for row in data["articles"]} >= {"REVIEW_PENDING", "STOPPED_UNCERTAIN"}
    assert data["automatic_publisher_queue"] is False
