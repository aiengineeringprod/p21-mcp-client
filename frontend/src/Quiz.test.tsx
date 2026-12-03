// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test } from "vitest";
import Quiz from "./Quiz";
import { quizzes } from "./knowledge-data";

afterEach(cleanup);

const TRACKS = Object.keys(quizzes);
const FIRST_TRACK = TRACKS[0];
const SECOND_TRACK = TRACKS[1];

function articleFor(prompt: string): HTMLElement {
  const article = screen.getByRole("heading", { name: prompt }).closest("article");
  if (!article) throw new Error("Question container is missing");
  return article;
}

test("provides at least four learning tracks with at least seven questions each and valid answer keys", () => {
  expect(TRACKS.length).toBeGreaterThanOrEqual(4);
  for (const track of TRACKS) {
    expect(quizzes[track].length, track).toBeGreaterThanOrEqual(7);
    for (const question of quizzes[track]) {
      expect(question.options.length).toBeGreaterThanOrEqual(3);
      expect(question.correct).toBeGreaterThanOrEqual(0);
      expect(question.correct).toBeLessThan(question.options.length);
      expect(question.explanation.length).toBeGreaterThan(20);
    }
  }
});

test("requires every answer, grades the selected track, and resets on track change", async () => {
  const user = userEvent.setup();
  render(<Quiz />);
  const count = quizzes[FIRST_TRACK].length;
  const grade = screen.getByRole("button", { name: `Check all ${count} answers` });
  expect(grade.hasAttribute("disabled")).toBe(true);
  for (const question of quizzes[FIRST_TRACK]) {
    await user.click(within(articleFor(question.prompt)).getByRole("button", {
      name: `${String.fromCharCode(65 + question.correct)} ${question.options[question.correct]}`,
    }));
  }
  await user.click(grade);
  expect(screen.getByRole("status").textContent).toContain(`${count} / ${count} correct`);
  await user.click(screen.getByRole("button", { name: SECOND_TRACK }));
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.getByRole("button", { name: `Check all ${quizzes[SECOND_TRACK].length} answers` }).hasAttribute("disabled")).toBe(true);
});

test("does not grant credit for an incorrect answer", async () => {
  const user = userEvent.setup();
  render(<Quiz />);
  for (const question of quizzes[FIRST_TRACK]) {
    const wrong = (question.correct + 1) % question.options.length;
    await user.click(within(articleFor(question.prompt)).getByRole("button", {
      name: `${String.fromCharCode(65 + wrong)} ${question.options[wrong]}`,
    }));
  }
  await user.click(screen.getByRole("button", { name: `Check all ${quizzes[FIRST_TRACK].length} answers` }));
  expect(screen.getByRole("status").textContent).toContain(`0 / ${quizzes[FIRST_TRACK].length} correct`);
});
