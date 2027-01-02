"""Enter a single workspace or choose the fixture's legacy company."""

from playwright.async_api import expect


async def enter_company(page, section):
    company = page.get_by_role("button", name="Green Farm")
    heading = page.locator("h1").first
    await heading.filter(has_text="Green Farm").or_(company).first.wait_for()
    if await company.count():
        await company.click()
    await expect(heading).to_have_text("Green Farm")
    if await page.locator("#founderLinks").count():
        toggle = page.locator(".founderToggle")
        if await toggle.is_visible():
            await toggle.click()
        await (
            page.locator("#founderLinks")
            .get_by_role("button", name=section, exact=True)
            .click()
        )
