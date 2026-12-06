import { type ComponentProps, type KeyboardEvent, useState } from 'react';

export function ComboField(props: ComponentProps<'select'>) {
  const [query, setQuery] = useState('');

  function search(event: KeyboardEvent<HTMLSelectElement>) {
    const select = event.currentTarget;
    const { key } = event;
    if (!select.matches(':open')) {
      setQuery('');
      return;
    }
    if (
      event.ctrlKey ||
      event.metaKey ||
      event.altKey ||
      event.nativeEvent.isComposing
    )
      return;
    let next: string;
    if (key === 'Backspace') {
      next = Array.from(query).slice(0, -1).join('');
    } else if (key !== ' ' && Array.from(key).length === 1) {
      next = query + key;
    } else {
      if (key !== 'Shift') setQuery('');
      return;
    }
    event.preventDefault();
    setQuery(next);
    if (!next) return;
    const prefix = next.toLocaleLowerCase();
    const match = Array.from(select.options).find(
      (option) =>
        !option.matches(':disabled') &&
        option.label.trimStart().toLocaleLowerCase().startsWith(prefix),
    );
    match?.focus();
  }

  return (
    <select
      {...props}
      data-search={query || undefined}
      onKeyDown={search}
      onPointerDown={() => setQuery('')}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setQuery('');
      }}
    />
  );
}
