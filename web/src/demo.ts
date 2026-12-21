export const people = [
  ["Ada Okafor", "Engineering"],
  ["Daniel Mensah", "Operations"],
  ["Lara Bello", "Design"],
  ["Tomi Adebayo", "Finance"],
  ["Sam Cole", "Engineering"],
  ["Kemi James", "Operations"],
  ["Leo Chen", "Design"],
  ["Ife Obi", "Finance"],
  ["Ben Akin", "Engineering"],
  ["Zara Ali", "Design"],
  ["Nina Park", "Operations"],
  ["Noah Davis", "Engineering"],
];
export type Status = "Pending" | "Approved" | "Declined";
export type Leave = {
  person: number;
  start: number;
  end: number;
  status: Status;
};
export const initial: Leave[] = [
  { person: 0, start: 21, end: 23, status: "Pending" },
  { person: 1, start: 18, end: 19, status: "Approved" },
  { person: 2, start: 24, end: 25, status: "Pending" },
  { person: 3, start: 20, end: 22, status: "Approved" },
  { person: 4, start: 16, end: 17, status: "Declined" },
  { person: 5, start: 15, end: 16, status: "Approved" },
  { person: 6, start: 16, end: 19, status: "Approved" },
  { person: 7, start: 26, end: 28, status: "Pending" },
  { person: 8, start: 19, end: 20, status: "Approved" },
  { person: 9, start: 20, end: 20, status: "Approved" },
  { person: 10, start: 18, end: 21, status: "Approved" },
  { person: 11, start: 23, end: 23, status: "Declined" },
];
export function dates(r: Leave) {
  return "Jun " + r.start + (r.end !== r.start ? " – " + r.end : "");
}
export function validate(rows: Leave[], r: Leave) {
  if (
    !people[r.person] ||
    !Number.isInteger(r.start) ||
    !Number.isInteger(r.end) ||
    r.start < 15 ||
    r.end > 30 ||
    r.start > r.end
  )
    return "Choose a valid date range from June 15 to 30.";
  if (
    rows.some(
      (x) =>
        x.person === r.person &&
        x.status !== "Declined" &&
        x.start <= r.end &&
        x.end >= r.start,
    )
  )
    return "This person already has a request on those dates.";
  return "";
}
export function available(rows: Leave[], day: number) {
  return (
    people.length -
    new Set(
      rows
        .filter(
          (r) => r.status === "Approved" && r.start <= day && day <= r.end,
        )
        .map((r) => r.person),
    ).size
  );
}
