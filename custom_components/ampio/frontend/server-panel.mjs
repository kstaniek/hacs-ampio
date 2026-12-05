/** Group existing MSERV bindings for display without changing their HA types. */
const definitions = [
  {
    key: "outputs",
    title: "Wyjścia",
    heading: "Wyjście",
    actionLabel: "wyjście",
    nameLabel: "wyjścia",
    channelKind: "output",
    description:
      "Czujnik binarny pokazuje stan wyjścia. Przełącznik udostępnia sterowanie.",
  },
  {
    key: "inputs",
    title: "Wejścia",
    heading: "Wejście",
    actionLabel: "wejście",
    nameLabel: "wejścia",
    channelKind: "input",
    description: "Wejścia modułu, uporządkowane według numeru kanału.",
  },
  {
    key: "measurements",
    title: "Pomiary",
    heading: "Pomiar",
    actionLabel: "pomiar",
    nameLabel: "pomiaru",
    channelKind: "measurement",
  },
  {
    key: "other",
    title: "Inne funkcje",
    heading: "Numer",
    actionLabel: "funkcję",
    nameLabel: "funkcji",
    channelKind: "other",
  },
];

export function serverSections(module) {
  if (![10, 34, 38].includes(module.model) || module.kind !== "generic")
    return [];
  const sections =
    module.model === 10
      ? definitions
      : [
          {
            key: "measurements",
            title: module.model === 38 ? "Napięcia" : "Pomiary pogodowe",
            description:
              module.model === 34 ? "Pomiary starszej stacji M-METEO." : "",
            heading: "Pomiar",
            actionLabel: "pomiar",
            nameLabel: "pomiaru",
            channelKind: "measurement",
          },
          {
            key: "status",
            title:
              module.model === 38 ? "Diagnostyka zasilania" : "Stany stacji",
            heading: "Status",
            actionLabel: "status",
            nameLabel: "statusu",
            channelKind: "status",
          },
          definitions[3],
        ];
  const rows = module.rows.filter((r) => r.section !== "functions");
  const kind = (row) =>
    (module.model === 10
      ? ["input", "output", "measurement"]
      : ["measurement", "status"]
    ).includes(row.channel?.kind)
      ? row.channel.kind
      : "other";
  const number = (row) => Math.min(...(row.channel?.numbers || []));
  return sections
    .map((section) => ({
      ...section,
      rows: rows
        .filter((r) => kind(r) === section.channelKind)
        .sort((a, b) => number(a) - number(b) || a.key.localeCompare(b.key)),
    }))
    .filter((section) => section.rows.length);
}
