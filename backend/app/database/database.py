import datetime
import os
from dotenv import load_dotenv
from sqlalchemy import Column, DateTime, Float, Integer, String, URL, create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime, timezone

load_dotenv()

required_settings = ("DB_USER", "DB_PASSWORD", "DB_NAME")
missing_settings = [name for name in required_settings if not os.getenv(name)]
if missing_settings:
    raise RuntimeError("Missing MySQL settings in the project .env file: "
        + ", ".join(missing_settings)
    )

DATABASE_URL = URL.create(
    drivername="mysql+pymysql",
    username=os.environ["DB_USER"],
    password=os.environ["DB_PASSWORD"],
    host=os.getenv("DB_HOST", "localhost"),
    port=int(os.getenv("DB_PORT", "3306")),
    database=os.environ["DB_NAME"],
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# SQL Table Model to store generated recommendations
class SavedRecommendation(Base):
    __tablename__ = "recommendations"

    id = Column(Integer, primary_key=True, index=True)
    contact_name = Column(String(255), index=True)
    engine_type = Column(String(64))  # 'Collaborative', 'Majority_Reorder', or 'State_Majority'
    recommended_part_group = Column(String(255))
    recommended_qty = Column(Integer, nullable=True)
    recommendation_score = Column(String(64))
    state = Column(String(255), nullable=True)
    generated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class MajorityReorderRecommendation(Base):
    __tablename__ = "majority_reorders"
    id = Column(Integer, primary_key=True, index=True)
    contact_name = Column(String(255), index=True)
    recommended_part_group = Column(String(255))
    material = Column(String(255))
    material_desc = Column(String(512))
    previously_bought_qty = Column(Integer, nullable=True)
    recommended_qty = Column(Integer, nullable=True)
    recommendation_score = Column(String(64))
    state = Column(String(255), nullable=True)
    generated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class StateRecommendation(Base):
    __tablename__ = "same_state_recommendations"
    id = Column(Integer, primary_key=True, index=True)
    contact_name = Column(String(255), index=True)
    recommended_part_group = Column(String(255))
    previously_bought_qty = Column(Integer, nullable=True)
    recommended_qty = Column(Integer, nullable=True)
    recommendation_score = Column(String(64))
    state = Column(String(255), nullable=True)
    generated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    
class SameStateV2Contact(Base):
    __tablename__ = "same_state_v2_contacts"
    __table_args__ = {"extend_existing": True}
    id = Column(Integer, primary_key=True, autoincrement=True)
    contact_id = Column(String(128), index=True, nullable=True)
    contact_name = Column(String(255), index=True, nullable=False)
    state = Column(String(120), index=True, nullable=True)
    purchased_part_groups = Column(String(1024), nullable=True)
    generated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class SameStateV2Recommendation(Base):
    __tablename__ = "same_state_v2_recommendations"
    __table_args__ = {"extend_existing": True}
    id = Column(Integer, primary_key=True, autoincrement=True)
    state = Column(String(120), index=True, nullable=False)
    state_rank = Column(Integer, nullable=False)   # renamed from 'rank' (MySQL reserved word)
    part_group = Column(String(255), nullable=False)
    quantity_sold = Column(Float, nullable=False)
    generated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

# Initialize DB Tables
def init_db():
    inspector = inspect(engine)
    
    # Add generated_at column to recommendations table if missing
    if inspector.has_table("recommendations"):
        column_names = {
            column["name"]
            for column in inspector.get_columns("recommendations")
        }
        with engine.begin() as connection:
            if "generated_at" not in column_names:
                connection.execute(
                    text(
                        "ALTER TABLE recommendations "
                        "ADD COLUMN generated_at DATETIME DEFAULT CURRENT_TIMESTAMP"
                    )
                )
    
    # Add generated_at column to majority_reorders table if missing
    if inspector.has_table("majority_reorders"):
        column_names = {
            column["name"]
            for column in inspector.get_columns("majority_reorders")
        }
        with engine.begin() as connection:
            if "previously_bought_qty" not in column_names:
                connection.execute(
                    text(
                        "ALTER TABLE majority_reorders "
                        "ADD COLUMN previously_bought_qty INTEGER NULL"
                    )
                )
            if "generated_at" not in column_names:
                connection.execute(
                    text(
                        "ALTER TABLE majority_reorders "
                        "ADD COLUMN generated_at DATETIME DEFAULT CURRENT_TIMESTAMP"
                    )
                )

    # Add columns to same_state_recommendations table if missing
    if inspector.has_table("same_state_recommendations"):
        column_names = {
            column["name"]
            for column in inspector.get_columns("same_state_recommendations")
        }
        with engine.begin() as connection:
            if "previously_bought_qty" not in column_names:
                connection.execute(
                    text(
                        "ALTER TABLE same_state_recommendations "
                        "ADD COLUMN previously_bought_qty INTEGER NULL"
                    )
                )
            if "generated_at" not in column_names:
                connection.execute(
                    text(
                        "ALTER TABLE same_state_recommendations "
                        "ADD COLUMN generated_at DATETIME DEFAULT CURRENT_TIMESTAMP"
                    )
                )

    if inspector.has_table("recommendations"):
        column_names = {
            column["name"] for column in inspector.get_columns("recommendations")
        }
        if ("item_or_part_group" in column_names and "recommended_part_group" not in column_names):
            with engine.begin() as connection:
                connection.execute(
                    text("ALTER TABLE recommendations "
                        "CHANGE COLUMN item_or_part_group "
                        "recommended_part_group VARCHAR(255)"
                    )
                )

    # Ensure same_state_v2_recommendations has the correct columns (rename rank -> state_rank)
    if inspector.has_table("same_state_v2_recommendations"):
        column_names = {
            column["name"]
            for column in inspector.get_columns("same_state_v2_recommendations")
        }
        with engine.begin() as connection:
            if "part_group" not in column_names:
                connection.execute(
                    text(
                        "ALTER TABLE same_state_v2_recommendations "
                        "ADD COLUMN part_group VARCHAR(255) NOT NULL DEFAULT ''"
                    )
                )
            if "rank" in column_names and "state_rank" not in column_names:
                connection.execute(
                    text(
                        "ALTER TABLE same_state_v2_recommendations "
                        "CHANGE COLUMN `rank` state_rank INT NOT NULL DEFAULT 0"
                    )
                )
            if "recommended_qty" in column_names:
                connection.execute(
                    text(
                        "ALTER TABLE same_state_v2_recommendations "
                        "DROP COLUMN recommended_qty"
                    )
                )

    Base.metadata.create_all(bind=engine)


# DB Dependency for API Endpoints
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()