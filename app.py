from flask import request, jsonify
from sqlalchemy.exc import IntegrityError

@app.route('/api/products', methods=['POST'])
def create_product():
    data = request.get_json()
    
    # 1. Input Validation
    required_fields = ['name', 'sku', 'price', 'initial_quantity']
    if not data or not all(field in data for field in required_fields):
        return jsonify({"error": "Missing required fields"}), 400

    try:
        # 2. Start Transaction (Implicit in SQLAlchemy until commit)
        
        # Check if Product already exists (Global Catalog)
        product = Product.query.filter_by(sku=data['sku']).first()
        
        if not product:
            product = Product(
                name=data['name'],
                sku=data['sku'],
                price=data['price'] 
                # Removed warehouse_id from Product table based on requirements
            )
            db.session.add(product)
            db.session.flush() # Generate ID without committing transaction
        
        # 3. Update/Create Inventory
        # Assuming 'warehouse_id' is optional (if not provided, create product without stock)
        if 'warehouse_id' in data:
            inventory = Inventory(
                product_id=product.id,
                warehouse_id=data['warehouse_id'],
                quantity=data['initial_quantity']
            )
            db.session.add(inventory)

        # 4. Atomic Commit
        db.session.commit()
        
        return jsonify({"message": "Product processed", "product_id": product.id}), 201

    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Database integrity error (likely duplicate SKU or invalid Warehouse ID)"}), 409
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500
    





  from datetime import datetime, timedelta
from flask import Blueprint, jsonify

# Blueprint setup
alerts_bp = Blueprint('alerts', __name__)

@alerts_bp.route('/api/companies/<uuid:company_id>/alerts/low-stock', methods=['GET'])
def get_low_stock_alerts(company_id):
    """
    Returns low stock alerts for a specific company based on thresholds
    and recent activity.
    """
    alerts = []
    
    # 1. Fetch Inventory for this company where stock is low
    # Join logic: Inventory -> Product -> Warehouse (ensure company_id matches)
    # Logic: quantity <= (Inventory.reorder_point OR Product.low_stock_threshold)
    
    low_stock_items = db.session.query(Inventory, Product, Warehouse, Supplier).\
        join(Product, Inventory.product_id == Product.id).\
        join(Warehouse, Inventory.warehouse_id == Warehouse.id).\
        join(Supplier, Product.supplier_id == Supplier.id, isouter=True).\
        filter(Warehouse.company_id == company_id).\
        filter(Inventory.quantity <= Product.low_stock_threshold).all()

    for inv, prod, wh, sup in low_stock_items:
        
        # 2. Business Rule: Check for "Recent Sales Activity"
        # We query the audit log for outgoing stock in the last 30 days
        thirty_days_ago = datetime.utcnow() - timedelta(days=30)
        recent_activity = db.session.query(InventoryAuditLog).\
            filter(InventoryAuditLog.inventory_id == inv.id).\
            filter(InventoryAuditLog.created_at >= thirty_days_ago).\
            filter(InventoryAuditLog.change_amount < 0).\
            count()

        # If no recent sales, skip alert (Dead stock doesn't need urgent reordering)
        if recent_activity == 0:
            continue

        # 3. Calculate Days Until Stockout
        # Simple velocity calculation: (Sales last 30 days / 30)
        total_sold = db.session.query(func.sum(InventoryAuditLog.change_amount)).\
            filter(InventoryAuditLog.inventory_id == inv.id).\
            filter(InventoryAuditLog.created_at >= thirty_days_ago).\
            filter(InventoryAuditLog.change_amount < 0).\
            scalar() or 0
            
        daily_velocity = abs(total_sold) / 30
        days_left = int(inv.quantity / daily_velocity) if daily_velocity > 0 else 999

        # 4. Construct Response Object
        alerts.append({
            "product_id": prod.id,
            "product_name": prod.name,
            "sku": prod.sku,
            "warehouse_id": wh.id,
            "warehouse_name": wh.name,
            "current_stock": inv.quantity,
            "threshold": prod.low_stock_threshold,
            "days_until_stockout": days_left,
            "supplier": {
                "id": sup.id if sup else None,
                "name": sup.name if sup else "Unknown",
                "contact_email": sup.email if sup else None
            }
        })

    return jsonify({
        "alerts": alerts,
        "total_alerts": len(alerts)
    })
