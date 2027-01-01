import { useState } from "react";
import { Alert, Button, Form } from "react-bootstrap";
import { Link, Navigate } from "react-router-dom";
import AccessNotice, { noticeSubtitle } from "../components/alert/AccessNotice";
import PageLayout from "../components/PageLayout";
import { LOGIN } from "../data/chatbotApi";
import routeConstants from "../data/json/routeConstants.json";
import { useSession } from "../utils/useSession";

const FIELDS = [
  { name: "first_name", label: "First Name", autoComplete: "given-name", maxLength: 120 },
  { name: "last_name", label: "Last Name", autoComplete: "family-name", maxLength: 120 },
  { name: "email", label: "Email (optional)", type: "email", autoComplete: "email" },
  {
    name: "username",
    label: "Username",
    autoComplete: "username",
    autoCapitalize: "none",
    spellCheck: false,
    maxLength: 32,
    hint: "3 to 32 letters, numbers or underscores.",
  },
];

/** For the administrator: opened at /register, not linked from other pages. Login mode only. */
export default function Register() {
  const session = useSession();
  const [person, setPerson] = useState({ first_name: "", last_name: "", email: "", username: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const { status, mode, user } = session;

  if (status === "widget" || (status === "ready" && mode !== LOGIN)) {
    return <Navigate to={routeConstants.home} replace />; // no accounts here
  }
  if (status === "ready") {
    return (
      <PageLayout subtitle="You are signed in">
        <div className="gg-panel text-center">
          <p>Signed in as @{user.username}.</p>
          <Link to={routeConstants.home} className="btn gg-btn-blue">
            Open the chatbot
          </Link>{" "}
          <Button className="gg-btn-outline" onClick={session.signOut}>
            Sign out
          </Button>
        </div>
      </PageLayout>
    );
  }
  if (status !== "login") {
    return (
      <PageLayout subtitle={noticeSubtitle(session)}>
        <AccessNotice session={session} />
      </PageLayout>
    );
  }

  async function submit(event) {
    event.preventDefault();
    const values = Object.fromEntries(Object.entries(person).map(([key, value]) => [key, value.trim()]));
    if (!values.first_name || !values.last_name || !values.username) {
      setError("Please fill in your first name, last name and username.");
      return;
    }
    if (!values.email) delete values.email;
    setBusy(true);
    setError(null);
    try {
      await session.register(values);
    } catch (problem) {
      setError(problem.message);
    }
    setBusy(false);
  }

  return (
    <PageLayout subtitle="Create an account">
      <Form className="gg-panel" onSubmit={submit} noValidate>
        <p>Choose a unique username. You sign in with it on the home page.</p>
        {FIELDS.map(({ name, label, hint, ...input }) => (
          <Form.Group className="mb-3" controlId={name} key={name}>
            <Form.Label>{label}</Form.Label>
            <Form.Control
              {...input}
              value={person[name]}
              onChange={(event) => setPerson({ ...person, [name]: event.target.value })}
            />
            {hint && <Form.Text>{hint}</Form.Text>}
          </Form.Group>
        ))}
        {error && <Alert variant="danger">{error}</Alert>}
        <Button type="submit" className="gg-btn-blue w-100" disabled={busy}>
          Create account
        </Button>
        <p className="mt-3 mb-0 text-center">
          <Link to={routeConstants.home}>Sign in</Link>
        </p>
      </Form>
    </PageLayout>
  );
}
