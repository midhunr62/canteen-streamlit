CREATE TABLE IF NOT EXISTS users(id INT AUTO_INCREMENT PRIMARY KEY, username VARCHAR(40) NOT NULL UNIQUE,
 password VARCHAR(255) NOT NULL, role ENUM('manager','staff') NOT NULL DEFAULT 'staff');
CREATE TABLE IF NOT EXISTS items(id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(60) NOT NULL UNIQUE, meal_slot VARCHAR(20) NOT NULL,
 base_demand INT NOT NULL, unit_cost DECIMAL(8,2) NOT NULL, price DECIMAL(8,2) NOT NULL, shortage_penalty DECIMAL(8,2) NOT NULL,
 shelf_life_h INT NOT NULL, safe_max INT NOT NULL, CHECK(unit_cost>0));
CREATE TABLE IF NOT EXISTS sales(id INT AUTO_INCREMENT PRIMARY KEY, service_date DATE NOT NULL, item_id INT NOT NULL,
 units_prepared INT NOT NULL, units_sold INT NOT NULL, leftover_units INT NOT NULL, other_disposal INT NOT NULL DEFAULT 0,
 day_type ENUM('regular','exam','holiday_eve','closed') NOT NULL, event_flag TINYINT NOT NULL DEFAULT 0,
 UNIQUE(service_date,item_id), INDEX(service_date), FOREIGN KEY(item_id) REFERENCES items(id),
 CHECK(units_prepared=units_sold+leftover_units+other_disposal));
CREATE TABLE IF NOT EXISTS predictions(id INT AUTO_INCREMENT PRIMARY KEY, service_date DATE NOT NULL, item_id INT NOT NULL,
 forecast INT, recommended INT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(item_id) REFERENCES items(id));
CREATE TABLE IF NOT EXISTS overrides(id INT AUTO_INCREMENT PRIMARY KEY, prediction_id INT NOT NULL, user_id INT,
 final_qty INT NOT NULL, reason VARCHAR(200), FOREIGN KEY(prediction_id) REFERENCES predictions(id) ON DELETE CASCADE,
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL);
CREATE OR REPLACE VIEW item_report AS SELECT i.name item, COUNT(*) days, SUM(s.units_sold) sold, SUM(s.leftover_units) leftover,
 SUM(s.leftover_units*i.unit_cost) waste_cost, SUM(s.leftover_units=0) sold_out_days
 FROM sales s JOIN items i ON i.id=s.item_id GROUP BY i.id,i.name;
