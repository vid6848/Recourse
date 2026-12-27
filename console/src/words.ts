import type { Alarm, Fault, Single } from "./api.ts";

export const number = (value: number) => value.toLocaleString("en-US");
export const percent = (share: number) => `${Math.round(share * 100)}%`;
export const people = (count: number) => `${number(count)} ${count === 1 ? "person" : "people"}`;

const plain = (field: string) => field.replaceAll("_", " ");
const short = (sha256: string) => sha256.slice(0, 8);
const figure = (value: number) => Number(value.toPrecision(3)).toLocaleString("en-US");

export function when(from: string, to: string) {
  const day = new Date(from).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  const time = (at: string) => new Date(at).toLocaleTimeString("en-GB");
  return new Date(from).toDateString() === new Date(to).toDateString()
    ? `${day}, ${time(from)} to ${time(to)}`
    : `${day}, ${time(from)} to ${new Date(to).toLocaleString("en-GB")}`;
}

export const kinds: Record<Fault["kind"], string> = {
  unit_error: "Wrong unit",
  swapped_fields: "Swapped inputs",
  lost_values: "Lost values",
  wrong_cutoff: "Wrong cutoff",
  wrong_model: "Wrong model",
  bad_training: "Bad training data",
  combined: "Several faults",
};

export function cause(fault: Single): string {
  const who = fault.where ? `Supplier ${fault.where.supplier}` : "The bank";
  switch (fault.kind) {
    case "unit_error":
      return `${who} sent ${plain(fault.field!)} in the wrong unit.`;
    case "swapped_fields":
      return `${who} sent ${fault.fields!.map(plain).join(" and ")} in each other's place.`;
    case "lost_values":
      return `${who} sent wrong values for ${plain(fault.field!)}, and the right ones are not in the record.`;
    case "wrong_cutoff":
      return "The bank used the wrong approval cutoff.";
    case "wrong_model":
      return "The bank released the wrong model.";
    case "bad_training":
      return "The model learned from bad data.";
  }
}

export function fix(fault: Single): string {
  const { multiply_by: by, set_cutoff: cutoff, use_model: model } = fault.correction ?? {};
  switch (fault.kind) {
    case "unit_error":
      return by! >= 1 ? `Multiply it by ${figure(by!)}.` : `Divide it by ${figure(1 / by!)}.`;
    case "swapped_fields":
      return "Swap them back.";
    case "lost_values":
      return "Send people to a specialist if a usual value could have got them approved.";
    case "wrong_cutoff":
      return `Go back to ${cutoff}.`;
    case "wrong_model":
      return `Go back to model ${short(model!)}.`;
    case "bad_training":
      return "Use five clean models, which must all agree.";
  }
}

export function noticed({ about }: Alarm): string {
  if (about.kind === "input") {
    const name = `Supplier ${about.supplier}'s ${plain(about.field)}`;
    return about.before === about.during
      ? `${name} stopped looking like it used to`
      : `${name} went from about ${figure(about.before)} to ${figure(about.during)}`;
  }
  const name = (value: string | number) => (about.kind === "model" ? short(String(value)) : value);
  return `The ${about.kind} changed from ${name(about.old)} to ${name(about.new)}`;
}

/** What the AI wrote about one alarm. Its last word counts. */
export function reason(conversation: { role: string; content: string }[], alarm: string) {
  for (const { role, content } of conversation.toReversed()) {
    if (role !== "assistant") continue;
    try {
      const said = JSON.parse(content).explanations.find((each: { alarms: string[] }) => each.alarms.includes(alarm));
      if (said) return said as { why: string; number: number | null; operation: string | null; note: number | null };
    } catch {
      // not a valid reply, so look at the one before
    }
  }
  return null;
}
