import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './',
  timeout: 30000,
  expect: {
    timeout: 5000,
  },
  fullyParallel: true,
  workers: 4,
  reporter: ['list'],
  use: {
    baseURL: 'http://localhost:8000',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'Chromium',
      use: {
        browser: 'chromium',
      },
    },
    {
      name: 'Firefox',
      use: {
        browser: 'firefox',
      },
    },
    {
      name: 'WebKit',
      use: {
        browser: 'webkit',
      },
    },
  ],
})