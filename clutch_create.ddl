-- Clutch - script tao co so du lieu (MySQL 8), dung cho VP: Tools > DB > Reverse DDL
-- 16 bang, 4 khoa "is a" (Table per subclass) + 16 khoa tu association

CREATE TABLE users (
  user_id        bigint       NOT NULL AUTO_INCREMENT,
  login_name     varchar(100) NOT NULL UNIQUE,
  password_hash  varchar(255) NOT NULL,
  full_name      varchar(100) NOT NULL,
  created_at     datetime     NOT NULL,
  PRIMARY KEY (user_id));

CREATE TABLE customer (
  user_id  bigint       NOT NULL,
  phone    varchar(15)  NOT NULL UNIQUE,
  email    varchar(255) UNIQUE,
  PRIMARY KEY (user_id));

CREATE TABLE staff (
  user_id     bigint      NOT NULL,
  staff_code  varchar(20) NOT NULL UNIQUE,
  active      tinyint(1)  NOT NULL,
  PRIMARY KEY (user_id));

CREATE TABLE product (
  product_id   bigint        NOT NULL AUTO_INCREMENT,
  name         varchar(200)  NOT NULL,
  brand        varchar(100)  NOT NULL,
  description  varchar(5000) NOT NULL,
  sale_status  varchar(20)   NOT NULL,
  updated_at   datetime      NOT NULL,
  PRIMARY KEY (product_id));

CREATE TABLE shoe (
  product_id        bigint       NOT NULL,
  cut               varchar(10)  NOT NULL,
  cushioning        varchar(100) NOT NULL,
  court_type        varchar(10)  NOT NULL,
  signature_player  varchar(100),
  PRIMARY KEY (product_id));

CREATE TABLE accessory (
  product_id      bigint       NOT NULL,
  accessory_type  varchar(20)  NOT NULL,
  material        varchar(100) NOT NULL,
  compatibility   varchar(200),
  PRIMARY KEY (product_id));

CREATE TABLE sku (
  sku_id              bigint         NOT NULL AUTO_INCREMENT,
  product_id          bigint         NOT NULL,
  sku_code            varchar(40)    NOT NULL UNIQUE,
  color               varchar(50)    NOT NULL,
  size                varchar(20)    NOT NULL,
  current_price       decimal(12, 0) NOT NULL,
  available_quantity  int            NOT NULL,
  version             int            NOT NULL,
  PRIMARY KEY (sku_id));

CREATE TABLE product_image (
  image_id       bigint       NOT NULL AUTO_INCREMENT,
  product_id     bigint       NOT NULL,
  image_url      varchar(500) NOT NULL,
  display_order  int          NOT NULL,
  PRIMARY KEY (image_id));

CREATE TABLE image_embedding (
  embedding_id   bigint      NOT NULL AUTO_INCREMENT,
  image_id       bigint      NOT NULL,
  vector_json    json        NOT NULL,
  model_version  varchar(50) NOT NULL,
  index_version  varchar(50) NOT NULL,
  indexed_at     datetime    NOT NULL,
  PRIMARY KEY (embedding_id));

CREATE TABLE cart (
  cart_id      bigint      NOT NULL AUTO_INCREMENT,
  customer_id  bigint      UNIQUE,
  session_ref  varchar(64) NOT NULL UNIQUE,
  updated_at   datetime    NOT NULL,
  PRIMARY KEY (cart_id));

CREATE TABLE cart_item (
  cart_item_id  bigint   NOT NULL AUTO_INCREMENT,
  cart_id       bigint   NOT NULL,
  sku_id        bigint   NOT NULL,
  quantity      int      NOT NULL,
  added_at      datetime NOT NULL,
  PRIMARY KEY (cart_item_id));

CREATE TABLE orders (
  order_id      bigint         NOT NULL AUTO_INCREMENT,
  customer_id   bigint,
  order_code    varchar(20)    NOT NULL UNIQUE,
  request_id    varchar(64)    NOT NULL UNIQUE,
  created_at    datetime       NOT NULL,
  status        varchar(20)    NOT NULL,
  total_amount  decimal(14, 0) NOT NULL,
  PRIMARY KEY (order_id));

CREATE TABLE order_item (
  order_item_id          bigint         NOT NULL AUTO_INCREMENT,
  order_id               bigint         NOT NULL,
  sku_id                 bigint         NOT NULL,
  product_name_snapshot  varchar(200)   NOT NULL,
  color_snapshot         varchar(50)    NOT NULL,
  size_snapshot          varchar(20)    NOT NULL,
  unit_price             decimal(12, 0) NOT NULL,
  quantity               int            NOT NULL,
  PRIMARY KEY (order_item_id));

CREATE TABLE delivery_info (
  delivery_id       bigint       NOT NULL AUTO_INCREMENT,
  order_id          bigint       NOT NULL UNIQUE,
  recipient_name    varchar(100) NOT NULL,
  phone             varchar(15)  NOT NULL,
  address_snapshot  varchar(300) NOT NULL,
  PRIMARY KEY (delivery_id));

CREATE TABLE inventory_movement (
  movement_id  bigint       NOT NULL AUTO_INCREMENT,
  sku_id       bigint       NOT NULL,
  staff_id     bigint,
  order_id     bigint,
  delta        int          NOT NULL,
  reason       varchar(200) NOT NULL,
  source       varchar(10)  NOT NULL,
  occurred_at  datetime     NOT NULL,
  PRIMARY KEY (movement_id));

CREATE TABLE product_change_log (
  log_id         bigint        NOT NULL AUTO_INCREMENT,
  staff_id       bigint        NOT NULL,
  product_id     bigint        NOT NULL,
  sku_id         bigint,
  changed_field  varchar(20)   NOT NULL,
  old_value      varchar(5000) NOT NULL,
  new_value      varchar(5000) NOT NULL,
  changed_at     datetime      NOT NULL,
  PRIMARY KEY (log_id));

-- 4 khoa "is a" cua hai cay ke thua (Table per subclass)
ALTER TABLE customer  ADD CONSTRAINT customer_is_a  FOREIGN KEY (user_id)    REFERENCES users (user_id);
ALTER TABLE staff     ADD CONSTRAINT staff_is_a     FOREIGN KEY (user_id)    REFERENCES users (user_id);
ALTER TABLE shoe      ADD CONSTRAINT shoe_is_a      FOREIGN KEY (product_id) REFERENCES product (product_id);
ALTER TABLE accessory ADD CONSTRAINT accessory_is_a FOREIGN KEY (product_id) REFERENCES product (product_id);

-- 16 khoa tu association, ten rang buoc = nhan quan he
ALTER TABLE sku                ADD CONSTRAINT has_variant      FOREIGN KEY (product_id)  REFERENCES product (product_id);
ALTER TABLE product_image      ADD CONSTRAINT has_image        FOREIGN KEY (product_id)  REFERENCES product (product_id);
ALTER TABLE image_embedding    ADD CONSTRAINT is_encoded_as    FOREIGN KEY (image_id)    REFERENCES product_image (image_id);
ALTER TABLE cart               ADD CONSTRAINT owns             FOREIGN KEY (customer_id) REFERENCES customer (user_id);
ALTER TABLE cart_item          ADD CONSTRAINT contains_item    FOREIGN KEY (cart_id)     REFERENCES cart (cart_id);
ALTER TABLE cart_item          ADD CONSTRAINT selects          FOREIGN KEY (sku_id)      REFERENCES sku (sku_id);
ALTER TABLE orders             ADD CONSTRAINT places           FOREIGN KEY (customer_id) REFERENCES customer (user_id);
ALTER TABLE order_item         ADD CONSTRAINT includes         FOREIGN KEY (order_id)    REFERENCES orders (order_id);
ALTER TABLE order_item         ADD CONSTRAINT refers_to        FOREIGN KEY (sku_id)      REFERENCES sku (sku_id);
ALTER TABLE delivery_info      ADD CONSTRAINT ships_to         FOREIGN KEY (order_id)    REFERENCES orders (order_id);
ALTER TABLE inventory_movement ADD CONSTRAINT moves            FOREIGN KEY (sku_id)      REFERENCES sku (sku_id);
ALTER TABLE inventory_movement ADD CONSTRAINT adjusts          FOREIGN KEY (staff_id)    REFERENCES staff (user_id);
ALTER TABLE inventory_movement ADD CONSTRAINT causes           FOREIGN KEY (order_id)    REFERENCES orders (order_id);
ALTER TABLE product_change_log ADD CONSTRAINT records          FOREIGN KEY (staff_id)    REFERENCES staff (user_id);
ALTER TABLE product_change_log ADD CONSTRAINT has_history      FOREIGN KEY (product_id)  REFERENCES product (product_id);
ALTER TABLE product_change_log ADD CONSTRAINT changes_price_of FOREIGN KEY (sku_id)      REFERENCES sku (sku_id);
