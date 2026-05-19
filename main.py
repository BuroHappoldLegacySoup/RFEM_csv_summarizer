"""CLI entry: run wall-force summary on the default CSV (or extend this script)."""

from wall_forces import analyze_walls
#from wall_forces.config import DEFAULT_CSV


def main() -> None:
    analyze_walls(
        csv_path=r"C:\Users\vmylavarapu\Documents\Github\NonBHoM\RFEM_csv_summarizer\RC15 ! Surfaces ! Basic Internal Forces in Grid Points.csv",
        force_column="n_y",
        value_type="min",
        height_fraction=0.33,
        end_offset_m=1.0,
        min_width_for_ends_m=3.0,
    )


if __name__ == "__main__":
    main()
