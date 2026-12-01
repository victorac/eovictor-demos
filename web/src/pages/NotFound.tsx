import { Link } from "react-router-dom";

export default function NotFound() {
  return (
    <div className="page">
      <h1>Page not found</h1>
      <p className="muted"><Link to="/">Back to the demos</Link></p>
    </div>
  );
}
