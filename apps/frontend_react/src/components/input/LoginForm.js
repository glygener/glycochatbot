import { useState } from "react";
import { Alert, Button, Form } from "react-bootstrap";
import chatbotData from "../../data/json/chatbotData.json";
import { GLYGEN_CONTACT } from "../../envVariables";

const { login } = chatbotData;

export default function LoginForm({ onSignIn }) {
  const [username, setUsername] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    const name = username.trim();
    if (!name) {
      setError({ message: "Please enter your username." });
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSignIn(name);
    } catch (problem) {
      setError(problem);
      setBusy(false);
    }
  }

  return (
    <Form className="gg-panel" onSubmit={submit} noValidate>
      <p>Sign in with your username.</p>
      <Form.Group className="mb-3" controlId="username">
        <Form.Label>Username</Form.Label>
        <Form.Control
          autoFocus
          autoCapitalize="none"
          autoComplete="username"
          spellCheck={false}
          maxLength={32}
          value={username}
          onChange={(event) => setUsername(event.target.value)}
        />
      </Form.Group>
      {error && (
        <Alert variant="danger">
          {error.code === "user_not_found" ? login.unknownUsername : error.message}
        </Alert>
      )}
      <Button type="submit" className="gg-btn-blue w-100" disabled={busy}>
        {busy ? "Signing in..." : "Sign in"}
      </Button>
      <p className="mt-4 mb-0 text-center">
        {login.newAccount}{" "}
        <a href={GLYGEN_CONTACT} target="_blank" rel="noopener noreferrer">
          {login.contactLink}
        </a>
        .
      </p>
    </Form>
  );
}
