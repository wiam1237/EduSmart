import { useNavigation } from "../navigation";

export function Lien({ vers, children, className = "", actif = false }) {
  const { aller } = useNavigation();
  return (
    <a
      href={vers}
      className={`${className}${actif ? " actif" : ""}`}
      aria-current={actif ? "page" : undefined}
      onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) {
          return;
        }
        event.preventDefault();
        aller(vers);
      }}
    >
      {children}
    </a>
  );
}
