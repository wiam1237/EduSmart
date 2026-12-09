export function messageDe(detail, status) {
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail)) {
    const textes = detail.map((item) => item?.msg).filter(Boolean);
    if (textes.length > 0) {
      return textes.join(" ");
    }
  }
  return `Réponse inattendue (${status}).`;
}

export function erreursChamps(detail) {
  if (!Array.isArray(detail)) {
    return {};
  }
  const champs = {};
  for (const item of detail) {
    const loc = Array.isArray(item?.loc) ? item.loc : [];
    const champ = loc[loc.length - 1];
    if (typeof champ === "string" && item?.msg) {
      champs[champ] = item.msg;
    }
  }
  return champs;
}
