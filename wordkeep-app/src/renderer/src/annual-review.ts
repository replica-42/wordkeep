import type { BlogPost, Term } from '../../shared/api';

export interface ReviewSelection {
  kind: 'day' | 'month' | 'hour' | 'post';
  key: string;
  label: string;
  posts: BlogPost[];
}

export interface AnnualSummary {
  total: number;
  days: Map<string, BlogPost[]>;
  months: BlogPost[][];
  hours: BlogPost[][];
}

export function summarizeYear(posts: BlogPost[]): AnnualSummary {
  const days = new Map<string, BlogPost[]>();
  const months: BlogPost[][] = Array.from({ length: 12 }, () => []);
  const hours: BlogPost[][] = Array.from({ length: 24 }, () => []);
  for (const post of posts) {
    const day = days.get(post.date) ?? [];
    day.push(post);
    days.set(post.date, day);
    months[Number(post.date.slice(5, 7)) - 1]?.push(post);
    const hour = /^[^ T]+[ T](\d{2}):/.exec(post.createdAt)?.[1];
    if (hour !== undefined) hours[Number(hour)]?.push(post);
  }
  return { total: posts.length, days, months, hours };
}

export function busiest(groups: BlogPost[][]): number {
  let peak = -1;
  let largest = 0;
  groups.forEach((group, index) => {
    if (group.length > largest) {
      peak = index;
      largest = group.length;
    }
  });
  return peak;
}

const pad = (value: number) => String(value).padStart(2, '0');
export const formatCount = (value: number) => value.toLocaleString('zh-CN');
export const hourWindow = (hour: number) =>
  `${pad(hour)}:00–${pad(hour + 1)}:00`;

export function yearCalendar(year: string) {
  const start = Date.parse(`${year}-01-01T00:00:00Z`);
  const end = new Date(start);
  end.setUTCFullYear(end.getUTCFullYear() + 1);
  const dayMs = 86_400_000;
  const count = (end.getTime() - start) / dayMs;
  const firstRow = (new Date(start).getUTCDay() + 6) % 7;
  return {
    weeks: Math.ceil((count + firstRow) / 7),
    days: Array.from({ length: count }, (_, index) => {
      const date = new Date(start + index * dayMs);
      const slot = firstRow + index;
      return {
        date: date.toISOString().slice(0, 10),
        month: date.getUTCMonth(),
        row: (slot % 7) + 1,
        column: Math.floor(slot / 7) + 1,
      };
    }),
  };
}

type StoryPart = {
  id: string;
  text: string;
  emphasis?: 'ink' | 'total' | 'warm';
};

export function annualStory(
  summary: AnnualSummary,
  subject: '你' | '我',
  term?: Term,
): StoryPart[] {
  const month = busiest(summary.months);
  const hour = busiest(summary.hours);
  const parts: StoryPart[] = [
    { id: 'start', text: `这一年，${subject}在 ` },
    {
      id: 'days',
      text: `${formatCount(summary.days.size)} 天`,
      emphasis: 'ink',
    },
    { id: 'written', text: '里写了 ' },
    {
      id: 'total',
      text: `${formatCount(summary.total)} 篇`,
      emphasis: 'total',
    },
    { id: 'posts', text: '微博。' },
  ];
  const monthPosts = summary.months[month];
  if (
    monthPosts &&
    summary.months.some((group, index) => index !== month && group.length)
  ) {
    parts.push(
      { id: 'month', text: `${month + 1} 月`, emphasis: 'ink' },
      { id: 'busiest-month', text: '写得最多，有 ' },
      {
        id: 'month-count',
        text: `${formatCount(monthPosts.length)} 篇`,
        emphasis: 'ink',
      },
      { id: 'month-end', text: '。' },
    );
  }
  if (hour >= 0) {
    const period =
      hour === 23
        ? '晚上 11 点到午夜'
        : hour >= 18
          ? `晚上 ${hour - 12} 点到 ${hour - 11} 点`
          : hour === 0
            ? '午夜到凌晨 1 点'
            : `${hour} 点到 ${hour + 1} 点`;
    parts.push(
      { id: 'busiest-hour', text: '最常发博的是 ' },
      { id: 'hour', text: period, emphasis: 'warm' },
      { id: 'hour-end', text: '。' },
    );
  }
  if (term) {
    parts.push(
      { id: 'term', text: `「${term.text}」`, emphasis: 'warm' },
      { id: 'term-in', text: '在 ' },
      {
        id: 'term-count',
        text: `${formatCount(term.document_count)} 篇`,
        emphasis: 'ink',
      },
      { id: 'term-end', text: '博文里出现过。' },
    );
  }
  return parts;
}

export function originalExamples(term: Term, posts: BlogPost[]) {
  const byId = new Map(posts.map((post) => [post.id, post]));
  return term.examples.map((text, index) => {
    const id = term.example_post_ids?.[index];
    const post =
      id === undefined
        ? posts.find((item) => item.text.includes(text))
        : byId.get(id);
    return { text, post };
  });
}
