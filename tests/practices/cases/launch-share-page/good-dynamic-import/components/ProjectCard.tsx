export function ProjectCard({ name, description }: { name: string; description: string }) {
  return (
    <article>
      <h1>{name}</h1>
      <p>{description}</p>
    </article>
  );
}
