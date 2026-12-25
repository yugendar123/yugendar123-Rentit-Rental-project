def test_homepage_rental_faq_answers_common_customer_questions(make_client):
    response = make_client().get("/")

    assert response.status_code == 200
    assert 'id="rental-help"' in response.text
    assert "<details class=\"faq-item\">" in response.text
    assert "Does RentIt process payments?" in response.text
    assert "Monday to Wednesday counts as two rental days." in response.text
