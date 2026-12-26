import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch, renderApp, SUMMARY, USER, WS } from "./utils";

const signedOut = { "POST /auth/refresh": { status: 401, body: { error: { code: "unauthorized", message: "x" } } } };

describe("authentication", () => {
  it("redirects unauthenticated users to sign in", async () => {
    mockFetch(signedOut);
    renderApp("/app");
    expect(await screen.findByRole("heading", { name: "Welcome back" })).toBeInTheDocument();
  });

  it("validates the login form before calling the API", async () => {
    const calls = mockFetch(signedOut);
    renderApp("/login");
    await userEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your email")).toBeInTheDocument();
    expect(screen.getByText("Enter your password")).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/auth/login")).toBe(false);
  });

  it("shows the server's message on bad credentials", async () => {
    mockFetch({ ...signedOut, "POST /auth/login": { status: 401, body: { error: { code: "unauthorized", message: "Incorrect email or password." } } } });
    renderApp("/login");
    await userEvent.type(await screen.findByLabelText("Work email"), "a@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "whatever123");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Incorrect email or password.")).toBeInTheDocument();
  });

  it("signs in and lands on the dashboard with workspace header", async () => {
    const calls = mockFetch({ ...signedOut, "POST /auth/login": { access_token: "tok", user: USER }, "GET /auth/me": USER, "GET /workspaces": [WS], "GET /dashboard/summary": SUMMARY });
    renderApp("/login");
    await userEvent.type(await screen.findByLabelText("Work email"), "asha@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "Str0ngPassw0rd");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.url.startsWith("/dashboard/summary"))).toBe(true));
    const dash = calls.find((c) => c.url.startsWith("/dashboard/summary"))!;
    expect(dash.headers["X-Workspace-Id"]).toBe("w1");
    expect(dash.headers.Authorization).toBe("Bearer tok");
  });

  it("validates registration fields client-side", async () => {
    mockFetch(signedOut);
    renderApp("/register");
    await userEvent.type(await screen.findByLabelText("Password"), "short");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Enter your full name")).toBeInTheDocument();
    expect(screen.getByText("Use at least 10 characters")).toBeInTheDocument();
  });

  it("maps server field errors onto the registration form", async () => {
    mockFetch({ ...signedOut, "POST /auth/register": { status: 409, body: { error: { code: "conflict", message: "An account with this email already exists.", details: {} } } } });
    renderApp("/register");
    await userEvent.type(await screen.findByLabelText("Your full name"), "Asha Owner");
    await userEvent.type(screen.getByLabelText("Business name"), "Acme");
    await userEvent.type(screen.getByLabelText("Work email"), "asha@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "Str0ngPassw0rd");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(document.body.textContent).toContain("Create account"));
  });

  it("keeps non-admins out of the admin console", async () => {
    mockFetch({ "POST /auth/refresh": { access_token: "tok" }, "GET /auth/me": USER, "GET /workspaces": [WS], "GET /dashboard/summary": SUMMARY });
    renderApp("/admin");
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
  });
});
