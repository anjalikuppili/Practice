const { test } = require('@playwright/test');

test('admin dashboard desktop', async ({ page }) => {

    await page.goto('http://127.0.0.1:8080/login/');

    await page.locator('input[type="email"]').fill('jagadeesh@gmail.com');

    await page.locator('input[type="password"]').fill('Welcome@132');

    await page.getByRole('button', {
        name: 'SIGN IN SECURELY'
    }).click();

    await page.waitForURL('**/dashboard/**');

    await page.waitForSelector('text=Operations Overview');

    await page.screenshot({
        path: 'screenshots/admin-dashboard-desktop.png',
        fullPage: true
    });

});