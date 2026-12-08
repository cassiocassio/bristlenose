/**
 * The block menu in a browser: the list blockMenu.ts builds, drawn in the
 * insert menu's panel (`.bn-nb-insert`) at the pointer. The Mac app draws the
 * same list with AppKit instead (ReportContextMenu.swift), so this is never
 * shown there.
 *
 * A menu, not a dialog, with the house menu keys (useMenuKeyboard): ↑/↓ and
 * Home/End move, Return or Space chooses, Tab closes; Escape closes too, and so
 * does a press anywhere else, a scroll or a resize. Focus goes back to the page.
 */

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useTranslation, type UseTranslationOptions } from "react-i18next";
import { useMenuKeyboard } from "../../hooks/useMenuKeyboard";
import { blockMenuKey, type BlockMenu as Menu, type BlockMenuItem } from "./blockMenu";
import "./block-menu.css";

const STRINGS_OPTS = { bindI18nStore: "added" } as UseTranslationOptions<undefined>;

export function BlockMenuPanel({
  menu,
  x,
  y,
  page,
  onChoose,
  onClose,
}: {
  menu: Menu;
  x: number;
  y: number;
  /** Where focus goes back to when the menu closes: the page. */
  page: HTMLElement;
  onChoose: (item: BlockMenuItem) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation(["notebook", "common"], STRINGS_OPTS);
  const pageRef = useRef<HTMLElement | null>(page);
  useEffect(() => {
    pageRef.current = page;
  }, [page]);
  const { menuRef } = useMenuKeyboard({ open: true, onClose, triggerRef: pageRef });
  const [place, setPlace] = useState({ left: x, top: y });

  const words = (item: BlockMenuItem) => {
    const [key, count] = blockMenuKey(item);
    const [ns, ...rest] = key.split(".");
    return t(rest.join("."), count === undefined ? { ns } : { ns, count });
  };

  // Inside the window, as a native menu keeps itself.
  useLayoutEffect(() => {
    const el = menuRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    setPlace({
      left: Math.max(4, Math.min(x, window.innerWidth - r.width - 4)),
      top: Math.max(4, Math.min(y, window.innerHeight - r.height - 4)),
    });
  }, [x, y, menuRef]);

  useEffect(() => {
    const away = (e: Event) => {
      if (!(e.target instanceof Node) || !menuRef.current?.contains(e.target)) onClose();
    };
    const gone = () => onClose();
    const escape = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      onClose();
    };
    window.addEventListener("pointerdown", away, true);
    window.addEventListener("scroll", gone, true);
    window.addEventListener("resize", gone);
    window.addEventListener("blur", gone);
    window.addEventListener("keydown", escape, true);
    return () => {
      window.removeEventListener("pointerdown", away, true);
      window.removeEventListener("scroll", gone, true);
      window.removeEventListener("resize", gone);
      window.removeEventListener("blur", gone);
      window.removeEventListener("keydown", escape, true);
    };
  }, [onClose, menuRef]);

  return (
    <ul
      ref={menuRef}
      className="bn-nb-insert bn-nb-block-menu"
      role="menu"
      style={place}
      onContextMenu={(e) => e.preventDefault()}
    >
      {menu.map((group, g) => [
        g > 0 ? <li key={`sep-${g}`} role="separator" className="bn-nb-insert-sep" /> : null,
        ...group.map((item, k) => {
          const check = item.command === "heading";
          return (
            // A menu item (its role is set below, which the linter cannot read);
            // the keys are the menu's (useMenuKeyboard), Return clicks the row.
            // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-noninteractive-element-interactions
            <li
              key={`${item.command}-${g}-${k}`}
              role={check ? "menuitemcheckbox" : "menuitem"}
              aria-checked={check ? Boolean(item.on) : undefined}
              tabIndex={-1}
              className="bn-nb-insert-row"
              // The row under the pointer takes focus, so the arrow keys go on from it.
              onPointerEnter={(e) => e.currentTarget.focus()}
              // On release, as a Mac menu chooses; the press keeps the page's caret.
              onPointerDown={(e) => e.preventDefault()}
              onClick={() => onChoose(item)}
            >
              <span className="bn-nb-insert-face" aria-hidden="true">
                {check && item.on ? "✓" : ""}
              </span>
              <span>{words(item)}</span>
            </li>
          );
        }),
      ])}
    </ul>
  );
}
