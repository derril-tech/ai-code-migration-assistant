import { Entity, Column, PrimaryColumn, CreateDateColumn } from 'typeorm';

@Entity('audit_log')
export class AuditLog {
    @PrimaryColumn({ type: 'bigserial' })
    id: number;

    @Column({ name: 'org_id', type: 'uuid' })
    orgId: string;

    @Column({ name: 'user_id', type: 'uuid' })
    userId: string;

    @Column({ type: 'text' })
    action: string;

    @Column({ type: 'text' })
    target: string;

    @Column({ type: 'jsonb' })
    meta: Record<string, any>;

    @CreateDateColumn({ name: 'created_at' })
    createdAt: Date;
}
