import pytest
from playwright.sync_api import Page, expect

@pytest.mark.usefixtures("login")
class TestDashboard:
    
    def test_dashboard_loads(self, page: Page):
        """Test that the dashboard page loads successfully."""
        page.goto("/")
        expect(page).to_have_title("TaskFlow")
    
    def test_task_creation(self, page: Page):
        """Test that a new task can be created."""
        page.goto("/")
        # TODO: Add task creation steps
        expect(page).to_have_url("/")