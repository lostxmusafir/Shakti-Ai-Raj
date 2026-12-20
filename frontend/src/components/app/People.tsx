"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, type User } from "@/lib/api";
import { ROLES } from "@/lib/format";
import { ErrorNote } from "@/components/ui";
import { LeafLoader } from "@/components/LeafLoader";
import { messageOf } from "./workspace";

function Person({ person, self, onSaved }: { person: User; self: boolean; onSaved: (user: User) => void }) {
  const [role, setRole] = useState(person.role);
  const [unit, setUnit] = useState(person.unit_id ?? "");
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const changed = role !== person.role || unit !== (person.unit_id ?? "");

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setProblem(null);
    try {
      onSaved(await api.setAccess(person.id, role, unit));
    } catch (err) {
      setProblem(messageOf(err, "The change was not saved."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <li className="px-4 py-3">
      <form onSubmit={save} className="flex flex-wrap items-center gap-2">
        <div className="min-w-[12rem] flex-1">
          <p className="break-words font-medium">{person.name}</p>
          <p className="break-words text-[15px] text-soft">{person.email}</p>
        </div>
        <select
          aria-label={`Role for ${person.name}`}
          title={self ? "Another technical administrator has to change your role" : undefined}
          disabled={self}
          value={role}
          onChange={(event) => setRole(event.target.value as User["role"])}
          className="field h-10 w-auto"
        >
          {Object.entries(ROLES).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <input
          aria-label={`Unit for ${person.name}`}
          title="Letters, numbers, hyphens and underscores"
          required
          pattern="[A-Za-z0-9_\-]{1,60}"
          value={unit}
          onChange={(event) => setUnit(event.target.value)}
          className="field h-10 w-36"
        />
        <button type="submit" disabled={!changed || saving} className="btn btn-quiet">
          {saving ? "Saving" : "Save"}
        </button>
      </form>
      {problem ? (
        <p role="alert" className="mt-2 text-alert">
          {problem}
        </p>
      ) : null}
    </li>
  );
}

/** Roles and units, for technical administrators only. The server enforces the same rule. */
export function People({ me }: { me: string }) {
  const [people, setPeople] = useState<User[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const load = useCallback(() => {
    api
      .listUsers()
      .then((users) => {
        setPeople(users);
        setProblem(null);
      })
      .catch((err) => setProblem(messageOf(err, "The list of people did not load.")));
  }, []);
  useEffect(load, [load]);

  if (problem) return <ErrorNote onRetry={load}>{problem}</ErrorNote>;
  if (!people) return <LeafLoader label="Loading people" />;
  return (
    <ul className="banded overflow-hidden rounded-lg border border-rule bg-sheet">
      {people.map((person) => (
        <Person
          key={person.id}
          person={person}
          self={person.id === me}
          onSaved={(saved) => setPeople((list) => list?.map((item) => (item.id === saved.id ? saved : item)) ?? null)}
        />
      ))}
    </ul>
  );
}
